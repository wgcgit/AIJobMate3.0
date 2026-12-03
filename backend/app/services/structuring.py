"""JD 结构化 —— 把 JD 文本拆成要求项并推导权重

PRD §流程：结构化阶段产出「要求清单可展开，权重可查看可调」。

与 V2.0 的根本差异：
V2.0 让模型「匹配标准能力标签库」却从不给库看，模型自由发挥产出 15–30 个标签，
再靠字符串匹配回词表 —— 命中率低且不可控。
V3.1 把候选标签**实际列进提示词**，并要求模型在给定集合里选。

三段式产出：
1. 模型只做「切分」：把 JD 拆成一条条要求，并给出层级/措辞/位置/原文定位
2. 权重由 `scoring.py` 纯计算得出（模型不参与权重计算）
3. 能力对齐由 `vocabulary.py` 检索完成（模型只提供候选词，检索决定最终挂靠）

这样切分的不确定性被限制在「怎么切」，「切完算什么」完全确定可复现。
"""

import hashlib
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from app.services.llm import LLMClient
from app.services.scoring import (
    BASE_WEIGHT,
    assert_level_order,
    demote_level,
    raw_weight,
)
from app.services.vocabulary import TagEntry, VocabularyIndex

# 结构化提示词的版本 ✓ ✓ —— **改了提示词就要 bump** ✓ ✓
# （要求集是**按内容哈希缓存**的 ⇒ 不 bump ⇒ 旧要求集继续被复用 ✓ ✗
#   ⇒ 提示词改了等于没改 ✓ ✗。缓存键含这个版本 ⇒ 旧缓存自动失效 ✓ ✓）
STRUCTURING_PROMPT_VERSION = "v2"   # v2 (2026-12-03): 门槛的 required_signals 要写「简历里会出现的词」

# 段落分类关键词
_PARAGRAPH_RULES = [
    ("职责段", ["岗位职责", "工作内容", "职位描述", "主要职责", "工作职责", "你将要做", "职责描述"]),
    ("要求段", ["任职要求", "任职资格", "岗位要求", "我们希望你", "我们期待", "职位要求", "能力要求", "加分项", "优先"]),
    ("公司介绍", ["公司简介", "关于我们", "公司介绍", "企业介绍", "我们是谁"]),
    ("福利与其他", ["福利", "待遇", "薪资", "工作时间", "办公环境", "团队介绍", "其他"]),
]

# 措辞强度关键词
_WORDING_RULES = [
    ("必须", ["必须", "硬性", "至少", "需要具备", "应当", "务必"]),
    ("优先", ["优先", "加分", "更佳", "最好", "加分项"]),
    ("了解", ["了解", "接触过", "有过", "知道", "听说"]),
]

# 层级判定关键词
_LEVEL_RULES = [
    ("must", ["必须", "硬性", "必备", "核心", "根本", "不可或缺", "至少", "精通", "熟练掌握", "3年以上", "五年以上"]),
    ("core", ["熟悉", "掌握", "具备", "具有", "有相关经验", "能够", "独立", "负责", "深入"]),
    ("nice", ["了解", "接触过", "有一定", "基础"]),
]

# 门槛信号：硬性条件
_GATE_KEYWORDS = ["不得", "禁止", "不能", "无", "不可", "不接受", "必须无", "无不良", "无犯罪", "无以下", "不予"]


@dataclass
class StructuredRequirement:
    """结构化后的一条要求（尚未挂靠标签、尚未算权重）"""
    req_code: str
    text: str
    level: str
    paragraph: str
    wording: str
    count: int = 1
    source_span: Optional[Dict] = None
    is_gate: bool = False
    gate_rule: Optional[Dict] = None
    rubric: Dict = field(default_factory=dict)
    substitutes: List[str] = field(default_factory=list)
    conflict: int = 0
    capability: Optional[str] = None
    capability_tag_id: Optional[int] = None
    family_id: Optional[str] = None
    weight: float = 0.0
    weight_detail: Dict = field(default_factory=dict)
    signals: List[str] = field(default_factory=list)
    search_trace: Optional[Dict] = None


# ---------------------------------------------------------------- 文本工具


def classify_paragraph(line: str, context_before: str = "") -> str:
    """判断一行属于哪个段落。找不到归属时按「要求段」处理（JD 主体）。"""
    hay = (context_before + "\n" + line).lower()
    best = ("要求段", 0)
    for name, keys in _PARAGRAPH_RULES:
        for k in keys:
            if k.lower() in hay:
                # 段落标题通常在行首或刚出现过，给标题匹配更高权重
                weight = 2 if k.lower() in line.lower() else 1
                if weight > best[1]:
                    best = (name, weight)
                break
    return best[0]


def classify_wording(text: str) -> str:
    """措辞强度：必须 / 优先 / 了解。"""
    for name, keys in _WORDING_RULES:
        if any(k in text for k in keys):
            return name
    return "优先"


def classify_level(text: str) -> str:
    """层级：must / core / nice / plus。"""
    for name, keys in _LEVEL_RULES:
        if any(k in text for k in keys):
            return name
    return "nice"


def is_gate_requirement(text: str) -> bool:
    """是否门槛项：出现硬性禁止类表述。"""
    return any(k in text for k in _GATE_KEYWORDS)


def count_occurrences(text: str, keyword: str) -> int:
    """关键词在全文中的出现次数（用于 F 因子）"""
    if not keyword:
        return 1
    return max(1, text.count(keyword))


def find_span(full_text: str, quote: str) -> Optional[Dict]:
    """在原文中定位引用片段。找不到时返回 None（不伪造位置）。"""
    if not quote:
        return None
    quote = quote.strip()
    if not quote:
        return None
    idx = full_text.find(quote)
    if idx == -1:
        # 退一步：取前 10 字
        short = quote[:10]
        if len(short) < 4:
            return None
        idx = full_text.find(short)
        if idx == -1:
            return None
        quote = short
    return {"start": idx, "end": idx + len(quote), "quote": quote}


def jd_hash(text: str) -> str:
    """PRD §权重：jd_hash = 规范化全文哈希，去空白、统一全半角。

    权重只依赖 JD 文本，与用户、任何时间无关 —— 这个哈希是那个保证的锚点。
    """
    norm = re.sub(r"[\s　]+", "", text or "")
    norm = norm.replace("（", "(").replace("）", ")")
    norm = norm.replace("，", ",").replace("。", ".")
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()


def requirement_set_hash(requirements: List[StructuredRequirement]) -> str:
    """要求集哈希：结构变了就必须重算权重。

    **必须覆盖所有决定权重的输入**

    权重由 (层级, 段落, 次数, 措辞) 算出（见 `compute_weights`）。
    只哈希 (req_code, text, level) 是不够的：
    同一句话，措辞从「优先」变成「必须」，权重就变了，
    而哈希不变 —— 于是旧档案被当命中复用，用户拿到的权重是错的。

    PRD §权重：「任一参与计算的输入发生变化，都必须生成新的快照而不是复用旧的。」
    所以这几个字段一个都不能漏。
    """
    payload = "|".join(
        f"{r.req_code}:{r.text}:{r.level}:{r.paragraph}:{r.wording}:"
        f"{r.count}:{int(bool(r.is_gate))}"
        for r in requirements
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------- 提示词


STRUCTURING_SYSTEM = """你是资深的技术招聘分析师，负责把岗位 JD 拆解成结构化的要求清单。

你的职责边界（必须严格遵守）：
1. 你只负责**切分** JD：判断出「这个岗位要求了哪些能力」「每条要求出现在哪一段」
   「原文措辞的强弱」「是否为硬性门槛」。
2. 你**不计算权重**。权重由下游的确定性算法根据你给出的层级、段落、措辞、次数算出。
   不要输出任何权重数字、分数或百分比。
3. 你**不判定简历**。本次任务与简历无关，不要猜测候选人的情况。
4. 你**不编造标准能力标签名**。你可以给每条要求起一个简短的能力名
   （用于人工阅读），但它只是描述，不是受控词表里的规范名。
5. 每条要求必须给出 `quote`：JD 原文里**逐字**出现的片段。不要改写、不要润色。

切分原则：
- 一条要求 = 一个可被独立验证的能力/条件。不要把「熟悉 Java 和 Spring」合成一条，
  那是两条要求。
- 公司介绍、福利待遇通常不是岗位能力要求，标记段落为「公司介绍」或「福利与其他」即可，
  不要为它们硬造能力项。
- 硬性门槛（学历、年龄、证书、不可有竞业协议、无犯罪记录等）单独成条，
  并标记 `is_gate` 为 true。
- 要求条数控制在 8–30 条。少于 8 条说明切得太粗，多于 30 条说明切得太碎。
"""


def build_structuring_prompt(jd_text: str) -> str:
    """结构化提示词（此阶段不注入词表 —— 切分与对齐分离）"""
    return f"""请把下面的 JD 拆解成要求清单。

JD 正文：
---
{jd_text}
---

按如下 JSON 格式输出（严格 JSON，不要任何解释文字）：

{{
  "requirements": [
    {{
      "text": "该要求的简明表述（不超过 40 字）",
      "capability_hint": "该要求对应的能力名（简短描述，仅供人工阅读，不要编造规范名）",
      "level": "must | core | nice | plus",
      "paragraph": "职责段 | 要求段 | 公司介绍 | 福利与其他",
      "wording": "必须 | 优先 | 了解",
      "is_gate": false,
      "gate_rule": null,
      "rubric": {{}},
      "substitutes": [],
      "quote": "JD 原文中逐字出现的片段"
    }}
  ]
}}

字段说明：
- `level`：must=硬性必备/核心刚需；core=任职要求里的常规能力；nice=了解即可/加分；
  plus=纯加分项。与措辞强弱不是一回事 —— 「熟悉 Java」在要求段里通常是 core。
- `paragraph`：这条要求所在的段落。must/core 若落在「公司介绍」「福利与其他」，
  下游会自动降级，你不必自己降。
- `wording`：原文的措辞强度。出现「必须/硬性/至少」= 必须；「优先/加分/更佳」= 优先；
  「了解/接触过」= 了解；没有明确信号时按「优先」。
- `is_gate`：只有硬性门槛（学历、年龄、证书、竞业、犯罪记录、明确的禁止性条款）才为 true。
- `gate_rule`：门槛项填 {{"required_signals": [...], "min_scale": null, "bypassable": true}}，
  required_signals 写这条门槛需要的正向证据，**必须写成简历里会原样出现的词**
  （**多个候选词**，任一命中即算命中），例如：
  学历门槛写 ["本科", "学士", "硕士", "博士", "大专"]；
  专业门槛写 ["计算机", "软件工程", "计算机科学与技术", "电子信息"]；
  职称门槛写 ["工程师职称", "高级工程师", "中级工程师"]。
  ⚠️ **不要写成整句或改写过的说法** —— 像「本科学历或以上」这种改写，
  简历里查不到 ⇒ 门槛永远判「未提及」⇒ **等于把学历门槛作废了** ✓ ✗；
  非门槛项填 null。
- `rubric`：能提出量化/规模要求时填写（如 {{"min_years": 3, "scale": "日活百万级"}}），否则 {{}}。
- `substitutes`：等价能力路径，没有就空数组。
"""


# ---------------------------------------------------------------- 结构化


def structure_jd(
    jd_text: str,
    llm: LLMClient,
    index: Optional[VocabularyIndex] = None,
) -> Tuple[List[StructuredRequirement], List[str]]:
    """把 JD 结构化成要求清单。

    返回 (要求列表, 异常日志)。
    模型输出不合结构契约时，调用方按 PRD §分支与失败处理降级为规则匹配。
    """
    notes: List[str] = []
    raw = llm.chat_json(
        system=STRUCTURING_SYSTEM,
        user=build_structuring_prompt(jd_text),
        schema_hint="""{
  "requirements": [
    {"text": "...", "capability_hint": "...", "level": "must|core|nice|plus",
     "paragraph": "职责段|要求段|公司介绍|福利与其他", "wording": "必须|优先|了解",
     "is_gate": false, "gate_rule": null, "rubric": {}, "substitutes": [],
     "quote": "..."}
  ]
}""",
    )

    items = raw.get("requirements") if isinstance(raw, dict) else None
    if not isinstance(items, list) or not items:
        raise ValueError("结构化输出不含 requirements 数组")

    requirements: List[StructuredRequirement] = []
    for i, item in enumerate(items):
        if not isinstance(item, dict):
            continue
        text = (item.get("text") or "").strip()
        if not text:
            continue

        level = (item.get("level") or "nice").strip()
        if level not in BASE_WEIGHT:
            notes.append(f"第 {i + 1} 条层级「{level}」非法，按 nice 处理")
            level = "nice"

        paragraph = (item.get("paragraph") or "要求段").strip()
        if paragraph not in {"职责段", "要求段", "公司介绍", "福利与其他"}:
            notes.append(f"第 {i + 1} 段段落「{paragraph}」未知，按要求段处理")
            paragraph = "要求段"

        wording = (item.get("wording") or "优先").strip()
        if wording not in {"必须", "优先", "了解"}:
            wording = "优先"

        quote = (item.get("quote") or "").strip()
        span = find_span(jd_text, quote)
        if span is None:
            notes.append(f"第 {i + 1} 条的原文引用未能在 JD 中定位")

        is_gate = bool(item.get("is_gate"))
        gate_rule = item.get("gate_rule") if is_gate else None
        if is_gate and not isinstance(gate_rule, dict):
            gate_rule = {"required_signals": [], "min_scale": None, "bypassable": True}

        requirements.append(StructuredRequirement(
            req_code=f"R{i + 1:02d}",
            text=text,
            level=level,
            paragraph=paragraph,
            wording=wording,
            count=count_occurrences(jd_text, quote or text),
            source_span=span,
            is_gate=is_gate,
            gate_rule=gate_rule,
            rubric=item.get("rubric") or {},
            substitutes=item.get("substitutes") or [],
            capability=(item.get("capability_hint") or "").strip() or None,
        ))

    if not requirements:
        raise ValueError("结构化后没有任何有效要求")

    _apply_level_demotion(requirements, notes)
    return requirements, notes


def structure_jd_by_rules(jd_text: str) -> Tuple[List[StructuredRequirement], List[str]]:
    """模型不可用时的规则化结构化 —— PRD §错误码 E_SCHEMA_INVALID 的降级路径。

    **什么时候走这条路**

    模型输出不合结构契约（JSON 缺字段、要求数组为空），或者调用直接失败。
    PRD 写的是「无需操作，系统降级」—— 不是把错误甩给用户。

    **降级后能做什么、不能做什么**

    能：按行切出要求、判定段落与层级、定位原文位置、给出可追溯的引用。
    不能：算不出 `rubric`（量化要求）、`substitutes`（等价路径），
    也判断不了哪些是门槛 —— 这些要靠模型读语义。
    所以门槛项在降级模式下**一律不标 is_gate**：
    宁可漏报门槛（用户看不到「不可投」），也不误报（用户白投一轮）。

    降级出来的层级、引用一样进权重计算，用户看到的分数仍然有依据，
    报告里也会标明「本次为规则匹配，部分结论可能不准」。
    """
    notes: List[str] = [
        "模型结构化不可用，已降级为规则匹配：部分结论可能不准"
    ]
    requirements: List[StructuredRequirement] = []

    lines = [ln.strip() for ln in (jd_text or "").splitlines()]
    context = ""
    for raw in lines:
        line = raw.strip(" \t-•·*【】[]()（）")
        if not line:
            continue
        if len(line) < 4:
            context += raw + "\n"
            continue
        # 段落标题本身不是要求
        if line.endswith(("：", ":")) and len(line) <= 12:
            context += raw + "\n"
            continue

        paragraph = classify_paragraph(line, context)
        wording = classify_wording(line)
        level = classify_level(line)
        # 降级模式不标门槛 —— 见上面的说明
        span = find_span(jd_text, line)

        requirements.append(StructuredRequirement(
            req_code=f"R{len(requirements) + 1:02d}",
            text=line[:200],
            level=level,
            paragraph=paragraph,
            wording=wording,
            count=count_occurrences(jd_text, line),
            source_span=span,
            is_gate=False,
            gate_rule=None,
            rubric={},
            substitutes=[],
            capability=None,
        ))
        context += raw + "\n"

    if not requirements:
        raise ValueError("规则化结构化也没能切出任何要求")
    notes.append(f"规则匹配切出 {len(requirements)} 条要求，未识别门槛项")
    return requirements, notes


def _apply_level_demotion(
    requirements: List[StructuredRequirement], notes: List[str]
) -> None:
    """PRD §权重：must/core 的 source_span 落在公司介绍或福利段时降一级。

    降级在计算 E 之前执行。
    """
    for r in requirements:
        if r.level in ("must", "core") and r.paragraph in ("公司介绍", "福利与其他"):
            old = r.level
            r.level = demote_level(r.level)
            notes.append(f"{r.req_code} 位于「{r.paragraph}」，层级由 {old} 降为 {r.level}")


# ---------------------------------------------------------------- 冲突检测


# 层级强度序：用来判断两条要求是否「打架」
_LEVEL_STRENGTH = {"nice": 0, "plus": 1, "core": 2, "must": 3}


def detect_conflicts(requirements: List[StructuredRequirement]) -> List[str]:
    """标出 JD 内部的矛盾要求 —— PRD §分支与失败处理：

    「JD 内部矛盾 | 两条都保留并标冲突 | 提示 JD 不一致」。

    **怎么算矛盾**

    同一条能力（挂到同一个标准标签，或标题一致）出现两次，且两次的要求打架：

    1. 量化下限不同 —— 「3 年以上 Java 经验」与「5 年以上 Java 经验」。
       这是硬矛盾：到底要几年？
    2. 措辞强度一硬一软 —— 一处写「必须」，另一处写「了解」。
       这是软矛盾：用户按「必须」准备会过度投入，按「了解」准备可能不够。

    **哪些不算矛盾**

    只是层级不同、但方向一致（「必须精通 Java」与「优先熟悉 Java」）不算 ——
    那通常是 JD 写得啰嗦，不是自相矛盾。判成矛盾会平白让用户以为 JD 有问题。

    **矛盾项怎么处理**

    PRD 写「两条都保留」—— 不删任何一条。标上 `conflict`，
    用户在报告里能看到「这条和那条打架」，可以自己去问 HR。
    """
    notes: List[str] = []

    groups: Dict[str, List[StructuredRequirement]] = {}
    for r in requirements:
        key = _conflict_key(r)
        if not key:
            continue
        groups.setdefault(key, []).append(r)

    for key, group in groups.items():
        if len(group) < 2:
            continue

        # ---- 1. 量化下限打架
        years = {}
        for r in group:
            ry = r.rubric.get("min_years") if isinstance(r.rubric, dict) else None
            if ry is not None:
                years.setdefault(float(ry), []).append(r)
        if len(years) > 1:
            for rs in years.values():
                for r in rs:
                    r.conflict = 1
            vals = "、".join(f"{v:g} 年" for v in sorted(years))
            notes.append(
                f"JD 内部矛盾：同一项能力（{group[0].text[:20]}）出现不同的年限要求"
                f"（{vals}），已标冲突，相关条目均保留"
            )
            continue

        # ---- 2. 一硬一软
        # 只认**字面上的**「必须」与「了解」——「优先熟悉 Java」不算软，
        # 那只是措辞习惯。「必须精通 Java」+「了解 Java」才是真矛盾。
        hard = [r for r in group if r.wording == "必须"]
        soft = [r for r in group if r.wording == "了解"]
        if hard and soft:
            # 强度差距够大才算矛盾：must 对 nice 打架，
            # core 对 nice 只是强调程度不同。
            hard_lv = max(_LEVEL_STRENGTH.get(r.level, 2) for r in hard)
            soft_lv = min(_LEVEL_STRENGTH.get(r.level, 2) for r in soft)
            if hard_lv - soft_lv >= 2:
                for r in hard + soft:
                    r.conflict = 1
                notes.append(
                    f"JD 内部矛盾：同一项能力（{group[0].text[:20]}）既写成硬性要求，"
                    f"又写成了解即可，已标冲突，相关条目均保留"
                )

    return notes


def _conflict_key(r: StructuredRequirement) -> Optional[str]:
    """冲突分组的键：优先用标准标签 id，否则用标题归一。

    挂靠不上标准标签的要求没法按能力分组，退回按标题 ——
    标题一样就算同一件事，够用了。
    """
    if r.capability_tag_id:
        return f"tag:{r.capability_tag_id}"
    text = (r.text or "").strip()
    if len(text) < 4:
        return None
    return f"text:{text}"


# ---------------------------------------------------------------- 权重计算


def compute_weights(
    requirements: List[StructuredRequirement],
) -> Tuple[List[float], List[Dict], List[str]]:
    """按 PRD §权重 计算原始权重。

    返回 (归一化后的权重, 权重明细, 异常日志)。
    权重完全由 (层级, 段落, 次数, 措辞) 决定，不含任何模型输出 —— 可复现。
    """
    notes: List[str] = []
    details: List[Dict] = []

    raw: List[float] = []
    for r in requirements:
        w, e = raw_weight(r.level, r.paragraph, r.count, r.wording)
        raw.append(w)
        details.append({
            "base": BASE_WEIGHT[r.level],
            "e": round(e, 4),
            "paragraph": r.paragraph,
            "count": r.count,
            "wording": r.wording,
            "raw_weight": round(w, 6),
        })

    # 保序断言：任何一项的权重都严格大于任何低一层级的项
    try:
        assert_level_order([(r.level, w) for r, w in zip(requirements, raw)])
    except ValueError as e:
        notes.append(f"层级序被破坏：{e}")
        # 结构化异常处理：把违反顺序的项降级
        for i, r in enumerate(requirements):
            upper = [w for rr, w in zip(requirements, raw) if rr.level == r.level]
            lower_levels = {"must": ["core", "nice", "plus"], "core": ["nice", "plus"],
                             "nice": ["plus"], "plus": []}[r.level]
            for ll in lower_levels:
                lower = [w for rr, w in zip(requirements, raw) if rr.level == ll]
                if lower and raw[i] <= max(lower):
                    old = r.level
                    r.level = demote_level(r.level)
                    raw[i], e = raw_weight(r.level, r.paragraph, r.count, r.wording)
                    details[i].update({
                        "base": BASE_WEIGHT[r.level], "e": round(e, 4),
                        "raw_weight": round(raw[i], 6), "demoted_from": old,
                    })
                    notes.append(f"{r.req_code} 保序失败，层级由 {old} 降为 {r.level}")
                    break

    total = sum(raw)
    weights = [w / total for w in raw] if total > 0 else [0.0] * len(raw)
    for d, w in zip(details, weights):
        d["normalized_weight"] = round(w, 6)
    return weights, details, notes
