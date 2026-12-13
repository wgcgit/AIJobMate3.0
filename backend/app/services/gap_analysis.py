"""能力差距报告块 —— 把判定层算出的「哪里弱」翻译成「补什么、怎么补」

V3.2 正功能（PRD §V3.2「差距分类、分级、排序、补料反问」）。
规格：docs/superpowers/specs/2026-12-13-v32-能力差距报告块-design.md（唯一契约）
计划：docs/superpowers/plans/2026-12-13-v32-能力差距块.md §Task G1。

## 铁律：纯计算、零模型调用、不进打分路径

- 输入只有报告装配时内存里的 `judgement_items`（已落库判定的内存形状），
  输出只有 `GapBlock`（挂进报告响应 `report.gaps`）；
- **本模块不许被 scoring/judging/anchors/alignment/vocabulary 任何一处
  import，它也不 import 它们** —— 分类判据按规格 §3 的表在本模块内自算
  （角色阶、时效带边界都是几行的本地常量，不为一丁点复用去挂依赖）；
  隔离断言在 tests/test_gap_analysis.py（CI 可跑，Task G1 第 4 点）。
- 对历史分析同样生效：读同一份落库判定在装配时现算，无需迁移（规格 §8.1）。

## 分类 precedence（规格 §3 表 + §4 severity 阶梯的裁定）

一条要求同时命中多类时，取 severity 更急（P 数字更小）的那类；
同阶时按规格 §3 表的行序。实现上等价于下面的判定顺序：

1. 排除：`gate_state` 非空（门槛项已在门槛块展示，决策记录 #3）、
   `满足` 且 `score=5`（无差距）；
2. 年限门槛未达 —— took_over 且 related_years < n。它的 severity 走
   「未证明」阶梯（must P1 / core P2 / nice P3），压过 P4 的缺量化
   与同一条上的时效/半证/旁观；
3. 简历未证明 ⇒ 核心栈缺证（未证明档）；
4. 满足 s=4 ⇒ 缺量化（提升项，P4，决策记录 #4：文案是「提升」不是「缺陷」）；
5. 部分满足 ⇒ 按 `anchors.apply_anchor_table` 的成因分支序折回：
   时效带（>5y / 3–5y）→ 命中=1 半证 → 命中≥2 旁观。
   命中=0（证据存在但一条信号都没算数）不落五类判据的任何一格
   （规格 §3 字面）⇒ 不出项。

## 命中数从哪来

规格 §3 的「命中=1 / 命中≥2」读 `search_trace["hit_signal_count"]`
（模型判定路径写入的轨迹键）。纯计算路径与更老的快照里没有这个键 ——
此时按 (role, score) 折回最近的类：锚定表 s=2 的非带成因只有
「旁观近期」与「命中=1」，s=1 的非带成因只有「命中=0」——
所以 role=旁观 ⇒ 旁观类，score=2 ⇒ 半证类，其余不出项。
不崩、不出年限类（规格 §6：search_trace 缺 year_verify 键 ⇒ 不打扰）。
"""

from typing import List, Optional

from app.schemas.analysis import GapBlock, GapItem

# 展示前 3 条卡片（PRD「最该补的三条」），其余进折叠面板（规格 §4）。
GAP_VISIBLE_LIMIT = 3

# 时效带边界 —— **与 evidence.py 的 PRD 带语义一致（Task A 后）**：
#   recent = end >= now−3；带 = [now−5, now−3)；旧 = end < now−5
# （`evidence.detect_time_range` / `_enrich_time_range` 的真 5 年边界同款）。
# 无时间信息不分类 —— 「不知道」≠「很久以前」（与 anchors 现状同款）。
RECENT_WINDOW_YEARS = 3
STALE_WINDOW_YEARS = 5

# 锚年 —— 与判定层同源同值：`anchors._STALE_NOW_YEAR` 与
# `evidence.detect_time_range` 的默认都是 2026。**故意不取 datetime.now()**：
# 判定层锚死 2026，这里跟着锚死，差距块的时效带才不会和判定矩阵分叉。
DEFAULT_NOW_YEAR = 2026

# 角色阶 —— 与 anchors.ROLE_RANK 同值；本地一份常量，不 import 判定层。
_ROLE_RANK = {"主导": 3, "参与": 2, "旁观": 1}

# ---- 五类（规格 §3 表的类名，逐字）----
_CATEGORY_UNPROVEN = "核心栈缺证"
_CATEGORY_STALE = "时效过期"
_CATEGORY_BYSTANDER = "角色旁观"
_CATEGORY_QUANT = "缺量化"
_CATEGORY_YEARS = "年限门槛未达"

# ---- severity 阶梯（规格 §4 表）----
# 核心栈缺证有两档：「未证明」变体走未证明阶梯，「半证」变体走部分档阶梯；
# 年限门槛未达「按其级别走与核心栈缺证相同的级，不单独抬急」（§4 括注）。
# ⚠️ plus（加分项）与 nice 同级（2026-12-14 G3 真机走查裁定）：JD 结构化里
# plus 是「加了更好」的第四档，语义≈nice——此前防御折叠成 core 把加分项
# 未证明抬成 P2（report 15 的 R18/19/20 Kafka/高并发/秒杀压过真 core P3 项）。
_SEV_UNPROVEN = {"must": "P1", "core": "P2", "nice": "P3", "plus": "P3"}
_SEV_YEARS = {"must": "P1", "core": "P2", "nice": "P3", "plus": "P3"}
# 时效 / 半证 / 旁观一族：must P2、core P3、nice P3。
_SEV_PARTIAL = {"must": "P2", "core": "P3", "nice": "P3", "plus": "P3"}
# 缺量化：任何级别都 P4（§4）。
_SEV_QUANT = "P4"

_LEVELS = ("must", "core", "nice", "plus")


def build_gaps(judgement_items, now_year: Optional[int] = None) -> GapBlock:
    """把判定项折成差距块。纯函数 —— 不查库、不调模型、不改输入。

    `judgement_items`：报告装配内存里的判定项（pydantic JudgementItem 或
    同形状对象；鸭子类型只读字段，历史快照的旧 shape 行也能算，规格 §7）。
    `now_year`：锚年；None 用 `DEFAULT_NOW_YEAR`（与判定层同源同值）。
    """
    year = DEFAULT_NOW_YEAR if now_year is None else int(now_year)
    items: List[GapItem] = []
    for j in judgement_items or []:
        gap = _classify(j, year)
        if gap is not None:
            items.append(gap)
    # 排序键 (severity, −weight, req_code)（规格 §4）—— 确定性，无并列歧义。
    items.sort(key=lambda g: (int(g.severity[1:]), -g.weight, g.req_code))
    hidden = max(0, len(items) - GAP_VISIBLE_LIMIT)
    return GapBlock(items=items, hidden_count=hidden)


# ---------------------------------------------------------------- 分类


def _classify(j, year: int) -> Optional[GapItem]:
    # 排除一：门槛项已在门槛块展示（规格 §2 排除、决策记录 #3）。
    if getattr(j, "gate_state", None):
        return None
    state = getattr(j, "state", "") or ""
    score = getattr(j, "score", None)
    # 排除二：满足且满分 —— 无差距（规格 §2 排除）。
    if state == "满足" and score == 5:
        return None

    level = getattr(j, "level", None)
    if level not in _LEVELS:
        level = "core"  # 未知级别按中间档折（防御；正常数据只有三档）
    text = getattr(j, "text", "") or ""
    weight = float(getattr(j, "weight", 0.0) or 0.0)
    req_code = getattr(j, "req_code", "") or ""
    cited = list(getattr(j, "cited_evidence", None) or [])
    trace = getattr(j, "search_trace", None)
    trace = trace if isinstance(trace, dict) else {}

    # 年限门槛未达 —— severity 阶梯里最急的类，先判（模块 docstring 的裁定）。
    year_gap = _year_gap(req_code, text, weight, level, cited, trace)
    if year_gap is not None:
        return year_gap

    if state == "简历未证明":
        return GapItem(
            req_code=req_code,
            category=_CATEGORY_UNPROVEN,
            severity=_SEV_UNPROVEN.get(level, "P2"),
            text=text,
            # 规格 §3 模板：「这份 JD 要求 {text}。如果简历里确实做过，…」
            ask=(f"这份 JD 要求 {text}。如果简历里确实做过，"
                 "请在对应经历里补一段：用了什么、什么角色、什么结果。"),
            evidence_hint=_ev_codes(cited),
            weight=weight,
        )

    if state == "满足":
        if score == 4:
            # 缺量化（提升项）—— P4，文案定位「提升」不是「缺陷」（决策记录 #4）。
            # 模板里的 {量化线索} 用规格自带的示例内容（QPS/转化率/规模）填，
            # 不杜撰该要求专属的指标。
            return GapItem(
                req_code=req_code,
                category=_CATEGORY_QUANT,
                severity=_SEV_QUANT,
                text=text,
                ask=("这条已经算满足。若有 QPS/转化率/规模 数字，"
                     "补一句量化结果，这条能到满分。"),
                evidence_hint=_ev_codes(cited),
                weight=weight,
            )
        return None  # s=3（参与+近期）不落五类判据的任何一格

    if state == "部分满足":
        return _classify_partial(req_code, text, weight, level, cited,
                                 trace, score, year)

    return None  # 未知状态不分类（库里只有三态，防御）


def _classify_partial(req_code, text, weight, level, cited, trace,
                      score, year) -> Optional[GapItem]:
    """部分满足 —— 按 apply_anchor_table 的成因分支序折回（模块 docstring）。"""
    ends = _end_years(cited)
    band = _time_band(ends, year)
    if band in ("mid", "old"):
        end = max(ends)
        return GapItem(
            req_code=req_code,
            category=_CATEGORY_STALE,
            severity=_SEV_PARTIAL.get(level, "P3"),
            text=text,
            # 规格 §3 模板：「{text} 的证据停在 {end_year} 年。如果近 3 年内…」
            ask=(f"{text} 的证据停在 {end} 年。如果近 3 年内还在用，"
                 "请补最近一次使用的场景与结果。"),
            # 「evidence_hint 恒为 ev_code 列表」（2026-12-14 联合评审仲裁收敛为单一
            # 形状）—— 时效类年份由 ask 文案承载（「…的证据停在 {end} 年」），
            # 不再往 hint 里塞数字尾巴（前端会把它当可点引用渲染错）。
            evidence_hint=_ev_codes(cited),
            weight=weight,
        )

    role = _max_role(cited)
    hit = trace.get("hit_signal_count")
    if isinstance(hit, bool):  # bool 是 int 子类，防一手
        hit = None

    if isinstance(hit, int):
        if hit == 1:
            return _half_proven(req_code, text, weight, level, cited)
        if hit >= 2 and role == "旁观":
            return _bystander(req_code, text, weight, level, cited)
        # 命中=0 等其余情形不落五类判据的任何一格（规格 §3 字面）⇒ 不出项。
        return None

    # 命中数未知（纯计算路径 / 旧快照的轨迹里没有这个键）——
    # 按 (role, score) 折回最近的类（模块 docstring「命中数从哪来」）。
    # ⚠️ 折回口径（2026-12-14 联合评审 MUST-FIX 2 修正）：s=1 的唯一非时效
    # 成因是**命中=0**（其余 s=1 成因都要求带旧日期证据 ⇒ 早被时效类截走），
    # 而「命中=0 不出项」是规格 §3 字面 —— 所以 (旁观, s=1) 折回 **None**，
    # 不许出「角色旁观」（旁观类要求命中≥2，与带 hit 键时的处理一致，
    # 不然同一行有无轨迹键结论翻转）。
    if role == "旁观" and score == 2:
        return _bystander(req_code, text, weight, level, cited)
    if score == 2:
        return _half_proven(req_code, text, weight, level, cited)
    return None


def _half_proven(req_code, text, weight, level, cited) -> GapItem:
    return GapItem(
        req_code=req_code,
        category=_CATEGORY_UNPROVEN,
        severity=_SEV_PARTIAL.get(level, "P3"),
        text=text,
        # 半证与未证明共用同一份模板（规格 §3 同类同模板）。
        ask=(f"这份 JD 要求 {text}。如果简历里确实做过，"
             "请在对应经历里补一段：用了什么、什么角色、什么结果。"),
        evidence_hint=_ev_codes(cited),
        weight=weight,
    )


def _bystander(req_code, text, weight, level, cited) -> GapItem:
    source = getattr(cited[0], "source", None) if cited else None
    seen = (source or "").strip() or "简历中的相关经历"
    return GapItem(
        req_code=req_code,
        category=_CATEGORY_BYSTANDER,
        severity=_SEV_PARTIAL.get(level, "P3"),
        text=text,
        # 规格 §3 模板：「这条要求看到你参与过 {项目/来源}。如果你其实是…」
        ask=(f"这条要求看到你参与过「{seen}」。"
             "如果你其实是主导或深度参与，请补上你的具体职责与产出。"),
        evidence_hint=_ev_codes(cited),
        weight=weight,
    )


def _year_gap(req_code, text, weight, level, cited, trace) -> Optional[GapItem]:
    """年限门槛未达：year_verify.took_over 且 related_years < n（规格 §3）。

    search_trace 缺 year_verify 键、或 took_over=False（守卫退回的观测行）
    ⇒ 不出年限类（规格 §6：不打扰）。
    """
    yv = trace.get("year_verify")
    if not isinstance(yv, dict):
        return None
    if not yv.get("took_over"):
        return None
    n = yv.get("n")
    related = yv.get("related_years")
    if not isinstance(n, int) or isinstance(n, bool):
        return None
    if not isinstance(related, int) or isinstance(related, bool):
        return None
    if related >= n:
        return None
    return GapItem(
        req_code=req_code,
        category=_CATEGORY_YEARS,
        severity=_SEV_YEARS.get(level, "P2"),
        text=text,
        # 规格 §3 模板：「JD 要求 {n} 年相关经验，简历可确认的相关时长为
        # {related_years} 年。如有更早的相关经历未写出，请补充起止年份。」
        ask=(f"JD 要求 {n} 年相关经验，简历可确认的相关时长为 {related} 年。"
             "如有更早的相关经历未写出，请补充起止年份。"),
        evidence_hint=_ev_codes(cited),
        weight=weight,
    )


# ---------------------------------------------------------------- 取数助手


def _ev_codes(cited) -> List[str]:
    """引用的 ev_code 列表（保序去重）。"""
    codes: List[str] = []
    for ev in cited:
        code = getattr(ev, "ev_code", None)
        if code and code not in codes:
            codes.append(str(code))
    return codes


def _end_years(cited) -> List[int]:
    """cited_evidence[].time_range.end_year —— 只收合法整数年份。"""
    ends: List[int] = []
    for ev in cited:
        tr = getattr(ev, "time_range", None)
        if not isinstance(tr, dict):
            continue
        end = tr.get("end_year")
        if isinstance(end, int) and not isinstance(end, bool):
            ends.append(end)
    return ends


def _time_band(ends: List[int], year: int) -> Optional[str]:
    """按**最新** end_year 分带（规格 §3「最新 end_year」）。

    recent = end >= now−3；mid = [now−5, now−3)；old = end < now−5；
    无时间信息（空列表）⇒ None —— 不分类（「不知道」≠「很久以前」）。
    边界与 evidence.py 的 PRD 带语义一致（Task A 后），见模块顶部常量。
    """
    if not ends:
        return None
    latest = max(ends)
    if latest >= year - RECENT_WINDOW_YEARS:
        return "recent"
    if latest >= year - STALE_WINDOW_YEARS:
        return "mid"
    return "old"


def _max_role(cited) -> Optional[str]:
    """命中证据按 role 取最高者（主导 > 参与 > 旁观）—— 与判定层同向。"""
    best = None
    rank = 0
    for ev in cited:
        role = getattr(ev, "role", None)
        r = _ROLE_RANK.get(role, 0)
        if r > rank:
            best, rank = role, r
    return best
