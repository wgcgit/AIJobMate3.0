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

from app.services.anchors import (
    COUNTING_GROUPS_KEY,
    COUNTING_SOURCE_DERIVED,
    COUNTING_SOURCE_KEY,
    COUNTING_SOURCE_VOCAB,
    mark_counting_basis,
)
from app.services.structuring import StructuredRequirement
from app.services.vocabulary import TagEntry, VocabularyIndex, retrieval_query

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
        # 检索查询串走 `retrieval_query`：capability 把原文里的具名 token
        # （Figma、Redis 这类拉丁词）改写丢了时，整串回退到要求原文 ——
        # 否则词面上够不着以具名做信号的标签（R16 归因，Task B）。
        query = retrieval_query(r.capability, r.text)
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
                # **计数口径的痕迹跟分组写在同一个地方** ——
                # 分组从哪来，这一层是**唯一知道**的；
                # 写在判定层就得靠「有没有分组」去猜（那就猜错了，
                # 空词表分支的派生短语会被标成词表口径）。
                mark_counting_basis(r)
                result.aligned += 1
                continue

            result.unaligned.append(r.req_code)
            r.signals = _fallback_signals(r)
            r.search_trace = {
                **trace.to_dict(),
                COUNTING_GROUPS_KEY: _fallback_counting_groups(r),
            }
            mark_counting_basis(r)
        else:
            result.unaligned.append(r.req_code)
            r.signals = _fallback_signals(r)
            # **空词表分支也要写检索轨迹**（终审 I-1a）。
            #
            # 这个分支以前**不写 `search_trace`** → 判定层读不到计数分组
            # → 静默退回旧口径（命中数 = |命中|）——
            # 正是 Task 12 花三轮修掉的旧口径。
            # 后果是「同一份简历，词表有没有 seed，分数不一样」。
            #
            # 这里没有 `trace` 对象（压根没跑检索），所以**照着
            # `SearchTrace.to_dict()` 的形状手写一份**：
            # 字段名与形状必须一致，前端的「展开查看检索范围」
            # 与排障时读轨迹的人都在按那套字段读。
            r.search_trace = {
                "query": query,
                "family_filter": family,
                "total_in_family": 0,
                "total_in_table": 0,
                "fallback_used": True,
                "notes": ["词表未加载（索引为空），本次未执行等价检索 —— "
                          "计数分组按派生信号兜底生成"],
                "candidates": [],
                COUNTING_GROUPS_KEY: _fallback_counting_groups(r),
            }
            # **这一支的口径是「派生细项」，不是「词表细项」** ——
            # 标记由分组自带的 `source` 决定（`mark_counting_basis` 内部读它）。
            mark_counting_basis(r)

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
    return {
        "aspects": aspects,
        "identity": identity,
        # **来源标记** —— 「这批细项是词表的」。
        # 计数规则只有一份，但**批次来源不同 ⇒ 同一条要求走不同分支会差一档**；
        # 排障的人要看得出走的是哪一支，不许靠猜。
        COUNTING_SOURCE_KEY: COUNTING_SOURCE_VOCAB,
    }


def _fallback_counting_groups(r: StructuredRequirement) -> Dict[str, List[str]]:
    """挂靠不上时的计数分组 —— 与 `_counting_groups_of` **同构**。

    | 组 | 内容 | 怎么数 |
    |---|---|---|
    | 细项 `aspects` | 要求原文派生的短语（**不含门槛信号**） | 各自算一项 |
    | 身份写法 `identity` | 能力名 | **合成一项**（同一个能力） |

    **必须与挂靠成功的分支同构**（终审 I-1b）。

    缺陷（终审实测）：未对齐分支把门槛信号当细项、把能力名当细项，
    于是**同一条要求、同一段证据，挂靠到词表就掉一档**
    （对齐时 n=1 部分满足/2，未对齐时 n=3 满足/4）。

    两条分支的**计数规则**相同（同一个 `count_hit_signals`），
    但**细项批次各有来源** —— 这是事实，不是 bug，也不是「同一份口径」：

    | | 细项从哪来 | 身份写法从哪来 | 来源标记 |
    |---|---|---|---|
    | 挂靠成功 | 词表条目的 `required_signals` | 标签名 + 同义词 | `vocab` |
    | 挂靠不上 | 要求原文派生的短语 | 能力名 | `derived` |

    ⚠️ **同一条要求、同一段证据，走不同分支会差一档** ——
    派生短语与简历原句的字面重合度高，命中的项更多，
    于是「部分满足/2」在未对齐分支上变成「满足/4」。
    **「计数规则只有一份」这句话只对规则成立，不对批次成立。**

    ⚠️ **要不要让两条分支用同一批细项，是一条口径决策** ——
    它会动分数基线，且与词表侧的整改耦合，**留给 V3.2**。
    这一层只负责**把走的是哪一支标出来**（`counting_basis`）。

    **门槛的正向信号不是证据细项。** `gate_rule.required_signals` 是
    「这条硬性条件怎么算通过」的判据 —— 门槛的状态由门槛三态判定说了算，
    不用命中数。它照样参与匹配（信号全集一个字都不改），
    但不参与「命中了几项证据信号」的计数。

    **能力名归身份，不归细项。** 能力名是「这个能力的名字」，
    是身份写法 —— 与词表分支里「标签名 + 同义词」同一个位置。
    归成细项的话，「同一种能力的不同写法」会被数成多项命中。
    """
    gate_signals = set(_gate_signals(r))
    aspects: List[str] = []
    for s in (r.signals or []):
        if not s or s in aspects:
            continue
        # **门槛信号不计入细项**（与挂靠成功的分支一致）。
        if s in gate_signals:
            continue
        aspects.append(s)
    identity: List[str] = []
    if r.capability and r.capability not in identity:
        identity.append(r.capability)
    return {
        "aspects": aspects,
        "identity": identity,
        # **来源标记** —— 「这批细项是要求原文派生的」，**不是词表的**。
        #
        # ⚠️ 这一支**偏松**：派生短语与简历原句的字面重合度高，
        # 同一条要求、同一段证据，挂上词表判「部分满足/2」、
        # 挂不上就判「满足/4」—— **差一档**。
        # 那是**口径决策**（要不要让未对齐要求也用词表细项），
        # **留给 V3.2**，这一层只负责**把它标出来**。
        COUNTING_SOURCE_KEY: COUNTING_SOURCE_DERIVED,
    }


def _gate_signals(r: StructuredRequirement) -> List[str]:
    """门槛的正向信号。

    挂靠到词表时它们**不算**细项 —— 门槛判据不是证据细项；
    挂靠不上时也一样不算（终审 I-1b：两条分支必须同构）。
    这个函数只用来**把它们从细项里剔出去**。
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
