"""年限验真通道（波 2）。

spec: docs/superpowers/specs/2026-12-12-v32-判定质量波-design.md §3。
注意：StructuredRequirement.count 是要求文本在 JD 的出现次数（喂权重），
不是年限 N —— 本通道自己从 requirement.text 抽「N 年以上」的 N。

本模块是**纯函数**：不 import judging，不碰设置，不落库。
接线在判定层（`judging.judge_requirement`，波 2 Task 3，默认关）。
"""
import re
from typing import Any, Dict, List, Optional, Sequence

# 年限通道的工作经历来源名 —— 与 `EvidenceBlock.source` 的取值一致。
# 聚合器的默认参数与判定层的轨迹预筛都用它 —— **这根字符串只有一份**。
WORK_SOURCE = "工作经历"

# 年限通道在 `search_trace` 里的轨迹键 —— 波 2 Task 3 行为规格第 7 条。
YEAR_VERIFY_TRACE_KEY = "year_verify"

_CN_NUM = {
    "一": 1, "两": 2, "二": 2, "三": 3, "四": 4,
    "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10,
}

# 「N 年以上 / N 年及以上 / 至少 N 年 / N+ 年」——「3-5 年」这种区间不是本通道的形状
_MIN_YEARS = re.compile(
    r"(?:至少\s*)?(?P<n>\d+|[一二两三四五六七八九十]+)\s*年\s*(?:以上|及以上)|"
    r"(?:至少\s*)(?P<n2>\d+|[一二两三四五六七八九十]+)\s*年|"
    r"(?P<n3>\d+)\s*\+\s*年"
)

# 抽取灰形状（波 2.5 Task 1 裁定）：「N-M 年以上 / N-M 年及以上」是通道形状，
# **取下界 N**（保守 —— 旧正则落在「M 年以上」上抽到上界，等于替 JD 抬门槛）。
# 不带「以上/及以上」的裸区间（「3-5 年经验」）依旧不是通道形状（波 2 Task 1 钉子不动）。
_RANGE_MIN_YEARS = re.compile(
    r"(?P<lo>\d+)\s*[-–—~]\s*\d+\s*年\s*(?:以上|及以上)"
)


def _cn_to_int(s: str) -> int:
    if s.isdigit():
        return int(s)
    if s == "十":
        return 10
    if "十" in s:
        left, _, right = s.partition("十")
        ten = _CN_NUM.get(left, 1) * 10
        return ten + (_CN_NUM.get(right, 0) if right else 0)
    return _CN_NUM.get(s, 0)


def parse_min_years(text: str) -> Optional[int]:
    """从要求文本抽「N 年以上」的 N；抽不到或 N<1 返回 None。

    「N-M 年以上」区间取下界 N（波 2.5 Task 1 灰形状裁定）；
    裸区间「3-5 年经验」不是通道形状，返回 None。
    """
    if not text:
        return None
    m = _RANGE_MIN_YEARS.search(text)
    if m:
        lo = int(m.group("lo"))
        return lo if lo >= 1 else None
    m = _MIN_YEARS.search(text)
    if not m:
        return None
    n = _cn_to_int(m.group("n") or m.group("n2") or m.group("n3") or "")
    return n if n >= 1 else None


def aggregate_work_years(
    blocks,
    work_sources=(WORK_SOURCE,),
) -> Dict:
    """工作经历块的并集年限（跨段重叠去重，日历年覆盖口径）。

    口径裁定（控制器拍）：
    - 并集长度按**日历年覆盖**：区间合并后 Σ(end − start + 1)；
      相邻区间（start ≤ 前一 end + 1）视为连续合并
      （2018–2020 与 2021–2022 合成 2018–2022）。
      理由：确定性、单调；`end − start` 会把单段同年经历算成 0 年（荒谬），
      `+1` 口径对「≥N 年」判断略偏宽，由相关年限 60% 过滤兜住假阳性。
    - missing_ratio 分母 = source ∈ work_sources 的块总数（通道的输入人群）；
      没有任何工作经历块 ⇒ missing_ratio = 1.0。
    - 输入是鸭子类型：只读块的 .source 与 .time_range
      （兼容 EvidenceBlock 形状；time_range 由 detect_time_range 产出）。
    """
    dated = []
    total = 0
    for b in blocks:
        src = getattr(b, "source", "") or ""
        if src not in work_sources:
            continue
        total += 1
        tr = getattr(b, "time_range", None) or {}
        s, e = tr.get("start_year"), tr.get("end_year")
        if s is None or e is None:
            continue
        s_i, e_i = int(s), int(e)
        dated.append((s_i, max(e_i, s_i)))
    if not dated:
        return {"union_years": 0, "intervals": [], "blocks_total": total,
                "blocks_dated": 0, "missing_ratio": 1.0}
    dated.sort()
    merged: list = []
    for s, e in dated:
        if merged and s <= merged[-1][1] + 1:
            merged[-1][1] = max(merged[-1][1], e)
        else:
            merged.append([s, e])
    union = sum(e - s + 1 for s, e in merged)
    return {
        "union_years": union,
        "intervals": [list(iv) for iv in merged],
        "blocks_total": total,
        "blocks_dated": len(dated),
        "missing_ratio": round((total - len(dated)) / total, 4),
    }


def related_union_years(blocks) -> int:
    """相关工作年限 —— 「相关」块的时间并集（与 `aggregate_work_years` 同款口径）。

    **块级相关的判据**（波 2 Task 2 口径裁定，Task 3 接线时确认字段名）：
    该块在锚定表里**命中了对齐标签的信号** —— 判定层里即
    `MatchedEvidence.hit_signals` 非空（`anchors.AcceptedEvidence.hit_signals`
    同义；anchors.py 实际字段名就是 `hit_signals`，没有叫
    `required_signals_hit` 的字段，那个同名参数是「满足所需的命中数阈值」）。
    「哪些块算相关」由调用方筛好传进来 —— 本函数只做同款并集，
    不认识锚定表（保持纯函数、不 import judging/anchors）。

    输入与 `aggregate_work_years` 同款鸭子类型（读 .source 与 .time_range）；
    非 `WORK_SOURCE` 来源的块照旧会被筛掉。
    """
    return aggregate_work_years(blocks)["union_years"]


# 「相关年限占 N 的 ≥60%」的整数阈值 —— ceil(0.6 × N) 的**整数实现**。
# 不用浮点：0.6 进不了二进制（0.6×3=1.7999…），整数式 ceil(6N/10) 无此坑。
def _related_threshold(n: int) -> int:
    return (6 * n + 9) // 10


# 角色优先级 —— **从 anchors 导入同一张表**（波 2 Task 3 修复轮 Minor④）：
# 以前在这里抄过一份副本，审查指出抄两份就会漂（锚定表改角色序时
# 通道跟不上）⇒ 删副本、认 anchors.ROLE_RANK 这一份为单源。
# ⚠️ anchors 不是 judging —— 本模块「不 import judging」的纯函数纪律不变
# （anchors 只带 PRD 固定语义的数据表与纯计算，无判定逻辑）。
from app.services.anchors import ROLE_RANK  # noqa: E402


def _max_role(blocks, role_of) -> str:
    """块序列里的最高角色；没有块或全无角色时按「参与」（判定层同款保守默认）。"""
    best: Optional[str] = None
    best_rank = 0
    for b in blocks:
        role = role_of(b)
        rank = ROLE_RANK.get(role or "参与", 2)
        if rank > best_rank:
            best, best_rank = (role or "参与"), rank
    return best or "参与"


def _work_blocks_of(candidate_blocks) -> List:
    return [b for b in candidate_blocks
            if (getattr(b, "source", "") or "") == WORK_SOURCE]


def _has_quant(blocks) -> bool:
    """相关块里有没有量化结果 —— 锚定表 s=5 那一行的「有量化」条件。"""
    for b in blocks:
        if getattr(b, "result_quant", None):
            return True
        scale = getattr(b, "scale", None) or {}
        if scale.get("value"):
            return True
    return False


def _codes_of(blocks, limit: int = 5) -> List[str]:
    out: List[str] = []
    for b in blocks:
        code = str(getattr(b, "ev_code", "") or "")
        if code and code not in out:
            out.append(code)
        if len(out) >= limit:
            break
    return out


def year_channel_probe(
    requirement_text: str,
    candidate_blocks,
    related_flags: Sequence[bool],
) -> Dict[str, Any]:
    """年限通道的**观测行** —— 不管接不接管，给轨迹一行真数。

    行形状 = 行为规格第 7 条的键（**不含** `took_over` —— 那一个由
    接线层拿 `verdict_from_years` 的结果补上，本函数不做判定）：

        {"n", "union_years", "related_years", "blocks_dated",
         "blocks_total"}

    抽不出 N 时 `n` 为 None、各数为 0 —— 调用方（判定层）对
    非通道形状的要求**根本不会**调本函数，这个分支只是兜底。
    """
    n = parse_min_years(requirement_text or "")
    blocks = list(candidate_blocks or [])
    flags = list(related_flags or [])
    if len(flags) != len(blocks):
        raise ValueError("related_flags 与 candidate_blocks 必须一一对应")
    work = _work_blocks_of(blocks)
    agg = aggregate_work_years(work)
    related = [b for b, f in zip(blocks, flags) if f]
    return {
        "n": n,
        "union_years": agg["union_years"],
        "related_years": related_union_years(related),
        "blocks_dated": agg["blocks_dated"],
        "blocks_total": agg["blocks_total"],
    }


def verdict_from_years(
    requirement_text: str,
    candidate_blocks,
    related_flags: Sequence[bool],
    role_of,
) -> Optional[Dict[str, Any]]:
    """年限验真通道的裁决（**纯函数，不 import judging**）。

    输入：
    - `requirement_text`：要求原文 —— N 由这里抽（行为规格第 1 条；
      `StructuredRequirement.count` 是出现次数不是 N，与本函数无关）。
    - `candidate_blocks`：该要求的**简历级证据集**（波 2 Task 4.5 起：
      全部 `source=工作经历` 的块都进 U 的并集，不再限候选集 ——
      候选集漏掉 qualifying 块会把真满足杀成部分，Task 4 实测 1 条假杀）。
      鸭子类型，读 .source/.time_range/.ev_code/.role/.result_quant/.scale。
    - `related_flags`：与 `candidate_blocks` **一一对应**的布尔序列 ——
      「该块命中要求的（对齐）信号」。判定层传
      `bool(matcher_hit_signals(requirement, block))` —— 与
      `match_evidence`/模型路径同一个匹配函数，不许另写一份。
    - `role_of`：块 → 角色的取值函数（判定层传 `lambda b: b.role`）。

    返回 `None` = **通道不接管**（判定层走现状口径）；返回 dict 含
    `state / score / reason / missing_points / cited_ev / year_verify_basis`。

    **守卫（宁可少接管，不可瞎接管）**：
    - 抽不出 N ⇒ None（不是本通道的形状）；
    - 证据里没有工作经历块 ⇒ None；
    - `missing_ratio > 0.5`（时间数据缺一半以上）⇒ None；
    - 相关块与全部工作块的最高角色都是**旁观** ⇒ None ——
      锚定表的满足行没有「旁观」（现行规则旁观永远落不了满足），
      本通道不发明第五档之外的新规则，退回现状。

    **判定（波 2 Task 4.5 分支表，spec §3 保守版原意：60% 相关过滤
    作用于**整个通道**，包括总年限够的分支）**—— U=总年限，R=相关年限，
    T=ceil(0.6×N)：

    | 格子 | 裁决 |
    |---|---|
    | `R == 0`（U 够不够都一样） | **简历未证明** —— 完全不沾，年限够也不给满足 |
    | `U ≥ N` 且 `R ≥ T` | 满足（主导+量化→5、主导→4、参与→3） |
    | `U ≥ N` 且 `0 < R < T` | 在满足档上**降一档**（分数 −1，状态跟分数走） |
    | `U < N` 且 `R ≥ T` | 部分满足 s=2，reason 附差值 |
    | `U < N` 且 `0 < R < T` | 部分满足 s=1，reason 附差值与相关年限 |

    **分数（行为规格第 5 条，禁止新造数字）**—— 全部是锚定表现行数字：
    满足行的现行规则 = 主导+有量化→5、主导→4、参与→3
    （角色取**相关块**里的最高角色，与 PRD「命中证据按 role 取最高者」一致）。
    ⚠️ s=5 只认 `result_quant`/`scale.value` 的**在场**，不做 rubric 规模比对
    —— 本函数的入参里没有 rubric，宁可少给一档也不新造口径。

    **reason（行为规格第 6 条）**—— 真依据 + ev_code：
    「简历工作经历合计（日历年覆盖）X 年」起步，满足写达标、
    不足写差值、未证明写年限事实 + 「没有命中本条要求信号的工作经历」，
    一律附所引用块的 ev_code（现行 `compose_reason` 是锚定表摘要，
    表达不了年限依据，故自拼 —— 文案不碰 PRD 禁词清单里的任何表述）。
    """
    n = parse_min_years(requirement_text or "")
    if n is None:
        return None
    blocks = list(candidate_blocks or [])
    flags = list(related_flags or [])
    if len(flags) != len(blocks):
        raise ValueError("related_flags 与 candidate_blocks 必须一一对应")
    work = _work_blocks_of(blocks)
    if not work:
        return None
    agg = aggregate_work_years(work)
    if agg["missing_ratio"] > 0.5:
        return None

    related = [b for b, f in zip(blocks, flags) if f]
    related_work = _work_blocks_of(related)
    u = agg["union_years"]
    r = related_union_years(related_work)
    threshold = _related_threshold(n)

    # 角色取相关块的最高者；相关块为空（R==0）时退回工作块人群 ——
    # 引用与角色必须来自同一群块，否则「主导」没有着落。
    role_pool = related_work or work
    role = _max_role(role_pool, role_of)
    if role == "旁观":
        return None

    codes = _codes_of([b for b in work if _is_dated(b)])
    basis = {
        "n": n,
        "union_years": u,
        "related_years": r,
        "intervals": agg["intervals"],
        "blocks_dated": agg["blocks_dated"],
        "blocks_total": agg["blocks_total"],
        "missing_ratio": agg["missing_ratio"],
        "role": role,
        "downgraded": False,
    }
    code_note = f"（依据：{'、'.join(codes)}）" if codes else ""

    # ---- R==0 ⇒ 未证明（spec 保守版：完全不沾；总年限够也不给满足 ——
    #      旧版只在 U<N 时杀，放跑了 6 条跨域假满足，Task 4.5 修正）
    if r == 0:
        basis["threshold"] = threshold
        if u >= n:
            reason = (
                f"简历工作经历合计（日历年覆盖）{u} 年，达到要求的 {n} 年，"
                f"但没有一段工作经历命中本条要求信号{code_note}"
            )
            missing = f"工作经历合计 {u} 年，但没有命中本条要求信号的工作经历"
        else:
            reason = (
                f"简历工作经历合计（日历年覆盖）{u} 年，不足要求的 {n} 年，"
                f"且没有命中本条要求信号的工作经历{code_note}"
            )
            missing = f"工作经历合计 {u} 年，不足 {n} 年"
        return {
            "state": "简历未证明", "score": None,
            "reason": reason, "missing_points": missing,
            "cited_ev": [], "year_verify_basis": basis,
        }

    if u >= n:
        # ---- 总年限足够且沾边 ⇒ 满足；相关年限弱（0 < R < T）⇒ 降一档
        if role == "主导":
            score = 5 if _has_quant(related_work) else 4
        else:
            score = 3
        downgraded = r < threshold
        if downgraded:
            score -= 1
            basis["downgraded"] = True
        state = "满足" if score >= 3 else "部分满足"
        reason = f"简历工作经历合计（日历年覆盖）{u} 年，达到要求的 {n} 年"
        if downgraded:
            reason += (
                f"，但其中命中本条要求信号的仅 {r} 年"
                f"（不足 {n} 年的六成），降一档"
            )
        reason += code_note
        missing = f"命中本条要求信号的工作经历仅 {r} 年" if downgraded else ""
        basis["threshold"] = threshold
        return {
            "state": state, "score": score, "reason": reason,
            "missing_points": missing, "cited_ev": codes,
            "year_verify_basis": basis,
        }

    # ---- 总年限不足（U < N，此时 R > 0）
    diff = n - u
    if r >= threshold:
        state, score = "部分满足", 2
        reason = (
            f"简历工作经历合计（日历年覆盖）{u} 年，"
            f"距要求的 {n} 年差 {diff} 年{code_note}"
        )
        missing = f"工作经历合计 {u} 年，距 {n} 年还差 {diff} 年"
    else:
        state, score = "部分满足", 1
        reason = (
            f"简历工作经历合计（日历年覆盖）{u} 年，"
            f"距要求的 {n} 年差 {diff} 年，"
            f"且命中本条要求信号的仅 {r} 年{code_note}"
        )
        missing = f"工作经历合计 {u} 年，距 {n} 年还差 {diff} 年"
    basis["threshold"] = threshold
    return {
        "state": state, "score": score, "reason": reason,
        "missing_points": missing, "cited_ev": codes,
        "year_verify_basis": basis,
    }


def _is_dated(block) -> bool:
    tr = getattr(block, "time_range", None) or {}
    return tr.get("start_year") is not None and tr.get("end_year") is not None
