"""证据抽取 —— 把简历拆成带定位的证据块

PRD §数据表 evidence：source、time_range、role、action、tech、scale、result_quant、
raw_quote、span、confidence、verified。

两个硬要求：
1. `raw_quote` 必须逐字来自简历原文，判定阶段要回查（PRD §分支：引用不在原文 → 降级）
2. `role` 必须是 主导/参与/旁观 三选一 —— 它是 s 五档锚定表的第一判据

`verified` 在这里就标出来：抽取后立刻回查原文，比等到判定阶段再回查更早暴露问题。

## 提示词版本 `EVIDENCE_PROMPT_VERSION` ✓ ✓

⚠️ **改了抽取提示词就必须 bump 它** ✓ ✓ ——
因为证据集是**按内容哈希缓存**的（`app/services/input_cache.py`）✓ ✓
⇒ 不 bump ⇒ **旧证据集继续被复用** ✓ ✗ ⇒ 提示词改了等于没改 ✓ ✗。
"""

import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from app.services.llm import LLMClient

# 抽取提示词的版本 ✓ ✓ —— **改了提示词就要 bump** ✓ ✓
# （缓存键含这个版本 ⇒ 旧缓存自动失效 ✓ ✓ —— 见 `input_cache.py` ✓ ✓）
#
# v2（2026-12-03）：**技能栏与教育背景要抽** ✓ ✓
#   ⇒ 前端族原来**一条分都出不来**（覆盖度 0.568 < 0.60 ✓ ✗）——
#   根因是技能栏与教育背景**根本没被抽成证据** ✓ ✓
#   ⇒ 「精通 JavaScript」「熟悉 Webpack」「本科及以上学历」全是「简历未证明」✓ ✗
#   ⇒ 而简历里明明写着 ✓ ✓。
EVIDENCE_PROMPT_VERSION = "v2"

# 主导 / 参与 / 旁观的判定关键词（用于回查兜底）
_ROLE_KEYWORDS = {
    "主导": ["主导", "负责", "独立", "搭建", "从0到1", "从 0 到 1", "牵头", "主导设计",
             "主R", "owner", "总体设计", "制定", "推动落地", "核心开发", "主力"],
    "参与": ["参与", "协助", "配合", "配合完成", "共同", "协作", "团队开发", "辅助", "联调"],
    "旁观": ["了解", "接触", "试用", "跟进", "旁听", "旁站"],
}

# 量化结果识别
_QUANT = re.compile(
    r"(提升|降低|下降|增长|减少|节省|优化|达到|超过|完成|支撑|服务|处理|支持)\s*"
    r"[\d.]+\s*[%％]?"
    r"|[\d.]+\s*[%％]"
    r"|\d+\s*(万|亿|千|百)?\s*(人|用户|客户|条|次|单|QPS|TPS|DAU|MAU|UV|PV|行|个|台|万元|元)"
    r"|\d+\s*(倍|年|个月|天|周)"
)

# 时间区间识别
_TIME_RANGE = re.compile(
    r"(20\d{2}|19\d{2})\s*[.\-/年~至到]\s*(20\d{2}|19\d{2}|今|现在|至今)?"
    r"|(20\d{2})\s*年\s*(\d{1,2})\s*月"
    r"|(20\d{2})\s*年"
)

# 年份 —— **非捕获组**（Task A2，2026-12-13）：
# 旧写法 `(19|20)\d{2}` 的捕获组会让 `findall` 只回捕获串 "19"/"20"
# 而不是整匹配 ⇒ `detect_time_range` 回退路径上多年份 quote 的
# start/end 恒为 19/20 ⇒ end 恒 < 2021 ⇒ all_before_5y 假 True ⇒ s=1 假杀。
_YEAR = re.compile(r"(?:19|20)\d{2}")


@dataclass
class EvidenceBlock:
    """简历证据块"""
    ev_code: str
    raw_quote: str
    source: str = ""
    time_range: Optional[Dict] = None
    role: Optional[str] = None
    action: Optional[str] = None
    tech: Optional[str] = None
    scale: Optional[Dict] = None
    result_quant: Optional[str] = None
    span: Optional[Dict] = None
    confidence: str = "medium"
    verified: int = 0
    signals: List[str] = field(default_factory=list)


# ---------------------------------------------------------------- 解析工具


def find_quote_span(resume_text: str, quote: str) -> Optional[Dict]:
    """在简历原文中定位引用。找不到返回 None —— 不伪造位置。"""
    if not quote:
        return None
    q = quote.strip()
    if not q:
        return None
    idx = resume_text.find(q)
    if idx != -1:
        return {"start": idx, "end": idx + len(q)}

    # 逐行找（模型常做了空白归一）
    for line in resume_text.split("\n"):
        if q and (q in line or line.strip() in q):
            i = resume_text.find(line)
            if i != -1:
                return {"start": i, "end": i + len(line)}
    return None


def detect_role(text: str) -> str:
    """从文本判定角色主导程度。找不到明确信号时按「参与」处理。

    「参与」是保守默认值：把主导判低会让分数偏低（V2.0 的老毛病之一），
    把参与判高会让分数虚高。宁可中性。
    """
    for role, keys in _ROLE_KEYWORDS.items():
        if any(k in text for k in keys):
            return role
    return "参与"


def detect_time_range(text: str, now_year: int = 2026) -> Optional[Dict]:
    """抽取时间区间，算出是否最近 3 年内。"""
    m = _TIME_RANGE.search(text)
    if not m:
        return None
    years = [int(y) for y in _YEAR.findall(text)]
    if not years:
        return None
    start_year = min(years)
    # 单年份「自 X 年起」⇒ end=now_year（「自 X 年起=至今」语义）——
    # 既有设计选择，Task A2（2026-12-13）不改。
    end_year = max(years) if len(years) > 1 else now_year
    recent_3y = end_year >= now_year - 3
    # 「全部来自 5 年前」= **真 5 年边界**（Task A，2026-12-13）——
    # 旧实现 `< now_year - 3` 名 5 年实 3 年，把整池 3–5 年带的证据
    # 经 anchors.is_stale 抢进 s=1（PRD「3–5 年前 → s=2」那格因此是死的）。
    stale = end_year < now_year - 5
    return {
        "start_year": start_year,
        "end_year": end_year,
        "recent_3y": recent_3y,
        "stale_3_to_5y": (now_year - 5) <= end_year < (now_year - 3),
        "all_before_5y": stale,
    }


def _enrich_time_range(
    tr: Optional[Dict], quote: str, now_year: int = 2026
) -> Optional[Dict]:
    """补齐时间区间的派生标记。

    模型给的 time_range 通常只有 start_year / end_year，
    而判定要用的是 `recent_3y` / `stale_3_to_5y` / `all_before_5y` ——
    这些必须自己算，不能指望模型填。

    模型没给或给得不全时，从原文里抽。
    """
    detected = detect_time_range(quote, now_year=now_year)

    if not isinstance(tr, dict) or not tr:
        return detected

    merged = dict(tr)

    # 年份缺失时从原文补
    if merged.get("start_year") is None or merged.get("end_year") is None:
        if detected:
            merged.setdefault("start_year", detected["start_year"])
            merged.setdefault("end_year", detected["end_year"])

    start = merged.get("start_year")
    end = merged.get("end_year")
    if not isinstance(end, int):
        end = now_year

    merged["start_year"] = start
    merged["end_year"] = end
    merged["recent_3y"] = end >= now_year - 3
    merged["stale_3_to_5y"] = (now_year - 5) <= end < (now_year - 3)
    # 真 5 年边界（Task A，2026-12-13；与 detect_time_range 同款，
    # 旧实现 `end < now_year - 3` 名 5 年实 3 年）。
    merged["all_before_5y"] = end < now_year - 5
    return merged


def detect_result_quant(text: str) -> Optional[str]:
    """抽取量化结果。"""
    m = _QUANT.search(text)
    return m.group(0).strip() if m else None


def detect_scale(text: str) -> Optional[Dict]:
    """抽取规模信息（人数/量级/团队规模）。"""
    patterns = [
        (re.compile(r"(\d+)\s*(人|名)(团队|成员|同学|工程师)?", re.I), "人"),
        (re.compile(r"(日活|月活|DAU|MAU|日均|峰值|QPS|TPS)\s*[:：]?\s*([\d.]+\s*[万亿千百]?)", re.I), "指标"),
        (re.compile(r"([\d.]+\s*[万亿千百]?)\s*(条|单|次|行|笔|个)", re.I), "计数"),
    ]
    for pattern, unit in patterns:
        m = pattern.search(text)
        if m:
            return {"value": m.group(0).strip(), "unit": unit, "raw": m.group(0)}
    return None


# ---------------------------------------------------------------- 提示词


EVIDENCE_SYSTEM = """你是资深的技术招聘分析师，负责从简历中抽取**可验证的证据**。

核心要求：
1. `raw_quote` 必须**逐字**复制自简历原文。不要改写、不要润色、不要合并。
   如果你要引用的内容在原文里找不到，就不要抽这条证据。
2. 每条证据只覆盖**一个**动作或成果。不要把三件事写进一条。
3. `role` 判定主导/参与/旁观：
   - 主导：独立负责、主导设计、牵头、从0到1、核心开发、制定方案并落地
   - 参与：参与、协助、配合、协作、联调、共同完成
   - 旁观：了解、接触、试用、跟进、旁听
   判不出就填「参与」。
4. `result_quant` 只填原文里**明确写了数字**的成果。没写数字就填 null，不要推测。
5. `time_range` 填原文出现的时间。没有时间就填 null，不要编。
6. 不要抽取纯个人信息（姓名、联系方式）。**院校名称本身不算能力证据**，
   但**教育背景那一行该抽**（见第 9 条）。
7. 证据条数控制在 10–40 条。宁少勿滥 —— 抽出来的每条都必须是原文能回查的。
8. **技能栏 / 技术栈清单要抽** —— 它本身就是证据。
   「技能：JavaScript、TypeScript、Vue3…」这类清单证明的是「熟悉 / 掌握某技术」，
   而这类要求在简历里**只有技能栏能证明**：
   只抽工作经历 ⇒ 「精通 JavaScript」永远判「简历未证明」，
   而简历里明明写了 JavaScript ⇒ **抽取漏了 ⇒ 后面全错**。
   - **每个技术单独一条证据**（一条只覆盖一个技术）。
   - `raw_quote` 逐字复制清单里那一项（只复制那一个词，不要连整行）。
   - `source` 填「专业技能」。
   - `role` 填「参与」（清单里没写主导过什么 ⇒ 别写主导）。
   - **不要把整行清单合成一条**。
9. **教育背景要抽** —— 学历层次（大专/本科/硕士/博士）、专业、毕业年份本身就是证据，
   它证明的是「本科及以上学历」这类要求。
   - `raw_quote` 逐字复制那行教育信息（含院校名也可以 —— 逐字引用不是「把院校名当能力」）。
   - `source` 填「教育背景」。
   - `time_range` 填入学到毕业年份。
   - `role` 填「参与」。

输出字段：
- ev_code：E01、E02…
- raw_quote：逐字原文
- source：所在区块（工作经历 / 项目经验 / 专业技能 / 教育背景 / 其他）
- time_range：{"start_year": 2022, "end_year": 2024, "recent_3y": true} 或 null
- role：主导 / 参与 / 旁观
- action：做了什么（简明）
- tech：涉及的技术/工具（简明，无则 null）
- scale：{"value": "...", "unit": "..."} 或 null
- result_quant：原文里的量化结果，无则 null
- confidence：high / medium / low（证据描述清晰度）
"""


def build_evidence_prompt(resume_text: str) -> str:
    return f"""从下面简历中抽取证据块。

简历正文：
---
{resume_text}
---

按如下 JSON 输出（严格 JSON，不要解释文字）：

{{
  "evidence": [
    {{
      "ev_code": "E01",
      "raw_quote": "逐字原文片段",
      "source": "工作经历",
      "time_range": {{"start_year": 2022, "end_year": 2024}},
      "role": "主导",
      "action": "主导了支付网关的重构",
      "tech": "Java, Spring Cloud, MySQL",
      "scale": null,
      "result_quant": "接口 P99 从 800ms 降至 120ms",
      "confidence": "high"
    }}
  ]
}}
"""


# ---------------------------------------------------------------- 抽取


def extract_evidence(
    resume_text: str,
    llm: LLMClient,
) -> Tuple[List[EvidenceBlock], List[str]]:
    """抽取简历证据。

    返回 (证据列表, 异常日志)。抽取后立刻回查原文标记 verified。
    """
    notes: List[str] = []
    raw = llm.chat_json(
        system=EVIDENCE_SYSTEM,
        user=build_evidence_prompt(resume_text),
        schema_hint="""{
  "evidence": [
    {"ev_code": "E01", "raw_quote": "...", "source": "...", "time_range": null,
     "role": "主导|参与|旁观", "action": "...", "tech": null, "scale": null,
     "result_quant": null, "confidence": "high|medium|low"}
  ]
}""",
    )

    items = raw.get("evidence") if isinstance(raw, dict) else None
    if not isinstance(items, list):
        raise ValueError("证据抽取输出不含 evidence 数组")

    blocks: List[EvidenceBlock] = []
    for i, item in enumerate(items):
        if not isinstance(item, dict):
            continue
        quote = (item.get("raw_quote") or "").strip()
        if not quote:
            continue

        span = find_quote_span(resume_text, quote)
        if span is None:
            # PRD §分支与失败处理：引用不在原文 → 该条降级为推测或不渲染
            notes.append(f"第 {i + 1} 条证据的引用未能在简历中回查，已剔除")
            continue

        role = item.get("role")
        if role not in ("主导", "参与", "旁观"):
            role = detect_role(quote + " " + (item.get("action") or ""))

        tr = item.get("time_range")
        tr = _enrich_time_range(tr, quote)

        conf = item.get("confidence")
        if conf not in ("high", "medium", "low"):
            conf = "medium"

        blocks.append(EvidenceBlock(
            ev_code=f"E{i + 1:02d}",
            raw_quote=quote,
            source=(item.get("source") or "")[:50],
            time_range=tr,
            role=role,
            action=(item.get("action") or None),
            tech=(item.get("tech") or None),
            scale=item.get("scale") if isinstance(item.get("scale"), dict) else detect_scale(quote),
            result_quant=item.get("result_quant") or detect_result_quant(quote),
            span=span,
            confidence=conf,
            verified=1,
        ))

    if not blocks:
        raise ValueError("未抽到任何可回查的证据")

    return blocks, notes
