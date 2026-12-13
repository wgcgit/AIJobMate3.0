"""波 3 备料 —— 软素质口径候选实测（零模型调用、零生产行为变化）

## 任务出处 ✓ ✓

spec §1 波 3 原文：

> 「命中 1 且无近期 ⇒ s=1」对协作/沟通/意识类系统性过严；
> 给出 **2–3 个候选口径 + 各自实测影响量**，**主理人拍板后才改**。

⇒ ⇒ 本脚本**只备料、不改生产** ✓ ✓ ——
`backend/app/` 一行不动；锚定表的候选行为只活在下面的 monkeypatch 里；
跑完即恢复，进程退出就什么都不剩 ✓ ✓。

## 走查证据（U2，`exp/packs/走查结论_20261212.md`）✓ ✓

「判得过严」4 条（跨团队协作 / UIUX 协同 / 面试评估）：
证据真实命中但全是旧行 ⇒「命中 1 且无近期」s=1 ⇒ 锚定表口径，不是 bug ✓ ✓。

## 两个候选识别规则（这本身是口径的一部分，主理人要选）✓ ✓

| 规则 | 判据 | 数据来源 |
|---|---|---|
| **(a) 标签侧** | 对齐标签的**名称**含软素质词（协作/协同/沟通/协调/意识/态度/责任心/抗压/团队/素养/亲和/情绪/软技能/学习力/执行力/适应），剔除撞词的工艺/工具类（团队技术分享、产品市场协同PMF、设计协作工具） | 词表 DB 扫描（`soft_tag_ids`） |
| **(b) 文本侧** | 要求**原文**含软素质词（同词表 + 价值观/团队合作/跨团队） | 要求结构化文本 |

## 三个候选口径（每个都能机械执行、可回滚）✓ ✓

| 候选 | 机制 | 改的点 |
|---|---|---|
| **A 近期豁免** | 软素质类「命中 1 且无近期」s=1 → s=2 | `apply_anchor_table` 后处理（含 is_stale 分支的命中 1） |
| **B 窗口 3→5 年** | 软素质类「全部来自 5 年前」按**真 5 年边界**重算（end < now-5 才算过期）；3–5 年带不再被 `is_stale` 抢先进 s=1 | `compute_anchors` 后处理：重算 `is_stale`；`is_recent`/`any_3_to_5` 不动 |
| **C 命中证据无时间不惩罚** | 软素质类「命中 1 且**命中的证据**全部无时间信息」s=1 → s=2 | `compute_anchors` 盖章 + `apply_anchor_table` 后处理 |

⚠️ **C 与现状的重合要分清** ✓ ✓ —— 现状口径「没有时间信息时不按不近期扣分」
（`anchors.apply_anchor_table` 的 `recent_ok`）说的是**要求级**：全池无时间 ⇒ s=2。
C 说的是**证据级**：命中的那条证据没写时间、但同池**没命中**的旧行把要求连坐成 s=1 ——
这是现状管不到的缝隙 ✓ ✓。

## 量什么 ✓ ✓

每个「候选 × 识别规则」组合（3 × 2 = 6 个变体），对 50 组锚定集各报：

1. **翻转条数/方向**（状态或分数动了多少条、升级/持平/降级各几条）
2. **升级抽核**（升级条目连简历证据原文一起落盘，供人工审「放宽=放水」）
3. **四数变化**：未证明 / 出分组（对外，覆盖度护栏 0.60 在场）/ 出分组（矩阵，摘护栏）/
   对外 PRD 一致率 / 矩阵 PRD 一致率（算法同 `exp/variant_matrix.py`）

## 零模型调用 ✓ ✓

上游（结构化 + 抽证）走 `model_input_cache` 缓存，判定走纯计算路径
（`PER_ITEM_MODEL_JUDGING=False`）⇒ **全程零模型调用** ✓ ✓。
基线就是同一进程里不打补丁的那一遍判定 ⇒ 候选与基线**天然同源可比** ✓ ✓。

## 用法 ✓ ✓

```bash
cd backend
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/measure_wave3_candidates.py [--limit 2] [--out-dir <目录>]
```

⚠️ 产物默认写在系统临时目录的 `wave3_cand/` 下（不碰 `%TEMP%/aijm_caliber` 正本）；
正式跑用 `--out-dir` 指到仓库外目录 ✓ ✓。
⚠️ 没缓存的组会被跳过（同探针）⇒ 报告明说跳了几组 ✓ ✓（不猜、不补跑 ✓ ✗）。

## ✅ 2026-12-13 Task A 之后的状态 ✓ ✓

`all_before_5y` 旗已改成**真 5 年边界**（`end < now-5`，一般路径全类生效）⇒
本脚本的候选 B（软素质按真 5 年窗重算 `is_stale`）与生产一般路径
**算术等价** ⇒ 对基线的预期翻转 **0 条**。脚本原样保留，
作为「波 3 当时量到什么」的测量留痕（改了逻辑就不是当时量到的东西了）✓ ✓。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from contextlib import contextmanager
from dataclasses import replace as dc_replace
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HERE = Path(__file__).parent

#: 路径与 PRD 分位线/一致率算法**单源**复用波 1 实测脚本 ✓ ✓
from exp.measure_alignment_threshold import (  # noqa: E402
    MANIFEST_PATH,
    _read,
    _resolve,
    prd_agreement,
)

from exp import caliber_probe as probe_mod  # noqa: E402

# ---------------------------------------------------------------- 识别规则

#: **(a) 标签侧**：扫词表标签**名称**的软素质词 ✓ ✓
#: （2026-12-13 对 1346 条词表实扫：命中 65 条，见决策包 §识别规则）
SOFT_NAME_LEXICON: Tuple[str, ...] = (
    "协作", "协同", "沟通", "协调", "意识", "态度", "责任心", "抗压",
    "团队", "素养", "亲和", "情绪", "软技能", "学习力", "执行力", "适应",
)

#: **撞词的工艺/工具类假阳性** —— 人工剔除，决策包里写明 ✓ ✓
#: 设计协作工具 = Figma/蓝湖（工具）；产品市场协同PMF = 产品市场契合（工艺）；
#: 团队技术分享 = 技术布道（工艺）。
SOFT_TAG_EXCLUDE: frozenset = frozenset(
    {"团队技术分享", "产品市场协同PMF", "设计协作工具"}
)

#: **(b) 文本侧**：扫要求**原文**的软素质词 ✓ ✓
SOFT_TEXT_LEXICON: Tuple[str, ...] = (
    "协作", "协同", "沟通", "协调", "意识", "态度", "责任心", "抗压",
    "团队合作", "跨团队", "亲和", "情绪", "价值观", "素养", "适应", "执行力",
)


def soft_tag_ids(index) -> Set[int]:
    """从词表索引里扫出「软素质标签」id 集 —— **规则 (a) 的唯一实现** ✓ ✓。

    判据：标签名称含软素质词，且名称不在工艺/工具类剔除表里。
    同名标签跨族重复（沟通表达能力在 5 个族各有一条）全部纳入 ✓ ✓。
    """
    out: Set[int] = set()
    for entry in getattr(index, "entries", []):
        name = str(getattr(entry, "name", "") or "")
        if not name or name in SOFT_TAG_EXCLUDE:
            continue
        if any(k in name for k in SOFT_NAME_LEXICON):
            out.add(int(getattr(entry, "id", 0) or 0))
    return out


def is_soft_by_text(text: str) -> bool:
    """要求原文是否含软素质词 —— **规则 (b) 的唯一实现** ✓ ✓。"""
    t = text or ""
    return any(k in t for k in SOFT_TEXT_LEXICON)


# ---------------------------------------------------------------- 候选口径

VARIANTS: Dict[str, str] = {
    "A": "近期豁免：软素质「命中 1 且无近期」s=1→s=2",
    "B": "近期窗口 3→5 年：软素质「全部来自 5 年前」按真 5 年边界重算",
    "C": "命中证据无时间不惩罚：软素质「命中 1 且命中的证据全部无时间」s=1→s=2",
}

RULES: Dict[str, str] = {
    "tag": "标签侧（对齐标签 ∈ 软素质标签集）",
    "text": "文本侧（要求原文含软素质词）",
}

#: 走查「判得过严」的 3 条指名案例（第 4 条走查未指名）—— 报告里单独跟它们的去向 ✓ ✓
WALKTHROUGH_STRICT: Tuple[Tuple[str, str], ...] = (
    ("数据分析_04_cross_14_operation", "具备跨团队协作能力"),
    ("UI-UX设计_01_same_12_uiux", "与产品和前端团队协同"),
    ("人力资源_01_same_16_hr", "熟悉面试评估方法"),
    ("市场营销_01_same_15_marketing", "具备良好的沟通协作能力"),
)


def make_patches(
    candidate: str,
    orig_ca,
    orig_aat,
):
    """给定候选，返回补过的 `(compute_anchors, apply_anchor_table)` ✓ ✓。

    **补丁只装在「该要求是软素质类」的重判调用外面**（`patched_judging`），
    生产函数一行不动；进程内用完即还原 ✓ ✓。

    返回的函数签名与原函数一致；`orig_ca` / `orig_aat` 是装补丁前的原实现。
    """
    if candidate == "B":
        # **近期窗口 3→5 年**（真窗口版）✓ ✓
        #
        # ⚠️ **当时的旗语**（Task A 之前）：`all_before_5y` 的实际语义是「3 年以上前」
        # （旧 `evidence._enrich_time_range`：`all_before_5y = end < now - 3`）
        # ⇒ 整池证据都在 3–5 年带的要求会被 `is_stale` 分支**抢先进 s=1**，
        #   PRD 表「3–5 年前 → s=2」那格对这种池子是死的。
        #
        # 候选 B = **只对软素质类把 `is_stale` 重算回真正的 5 年边界**
        # （end < now-5 才算「全部来自 5 年前」）。
        # `is_recent` / `any_3_to_5` **一律不动** ⇒ n≥2 主导不会因此跳满足档
        # （那个放水风险只在候选 A 的射程里）✓ ✓。
        #
        # ✅ **2026-12-13 Task A 后**：旗已是真 5 年边界 ⇒ 本补丁与一般路径
        # 算术等价（预期翻转 0）；保留原实现作测量留痕，见文件头说明 ✓ ✓
        _NOW_YEAR = 2026  # 与 evidence.detect_time_range 的生产默认同款

        def ca_b(requirement, accepted, role):
            facts = orig_ca(requirement, accepted, role)
            flags = []
            for it in accepted:
                tr = it.evidence.time_range or {}
                if not tr:
                    flags.append(False)  # 「不知道」≠「很久以前」（与现状同款）
                    continue
                end = tr.get("end_year")
                flags.append(isinstance(end, int) and end < _NOW_YEAR - 5)
            return dc_replace(facts, is_stale=bool(accepted) and all(flags))

        return ca_b, None

    if candidate == "A":
        # **近期豁免**：命中 1 项且落到 s=1 ⇒ s=2（含 is_stale 分支的命中 1）。
        # 命中 0 项**不碰**（那是「证据找到了但一条没算数」，语义不同）✓ ✓。
        def aat_a(facts, required_signals_hit=2):
            state, score = orig_aat(facts, required_signals_hit)
            if facts.hit_signal_count == 1 and score == 1:
                score = 2
            return state, score

        return None, aat_a

    if candidate == "C":
        # **命中证据无时间不惩罚**：命中 1 项且 s=1、且**命中的证据**全部没写时间
        # ⇒ 不按「无近期」扣分（缺数据不瞎判，与学历 B1 同一原则）✓ ✓。
        # 「命中的证据带没带时间」在 compute_anchors 里盖章（apply_anchor_table
        # 只拿得到 facts，拿不到 accepted —— 属性随 facts 传过去）✓ ✓。
        def ca_c(requirement, accepted, role):
            facts = orig_ca(requirement, accepted, role)
            hit_items = [it for it in accepted if it.hit_signals]
            facts.w3_hit_has_time = any(
                bool(it.evidence.time_range) for it in hit_items
            )
            return facts

        def aat_c(facts, required_signals_hit=2):
            state, score = orig_aat(facts, required_signals_hit)
            if (facts.hit_signal_count == 1 and score == 1
                    and not getattr(facts, "w3_hit_has_time", True)):
                score = 2
            return state, score

        return ca_c, aat_c

    raise ValueError(f"未知候选：{candidate}")


@contextmanager
def patched_judging(candidate: str):
    """在 `judging` 模块上装候选补丁 —— 两条判定路径共用的档位算法都在那 ✓ ✓。

    `compute_tier_from_matched` 调的是模块全局名 ⇒ 补丁装在
    `app.services.judging` 上即生效；退出时**逐位还原** ✓ ✓。
    """
    import app.services.judging as judging_mod

    orig_ca = judging_mod.compute_anchors
    orig_aat = judging_mod.apply_anchor_table
    ca, aat = make_patches(candidate, orig_ca, orig_aat)
    if ca is not None:
        judging_mod.compute_anchors = ca
    if aat is not None:
        judging_mod.apply_anchor_table = aat
    try:
        yield
    finally:
        judging_mod.compute_anchors = orig_ca
        judging_mod.apply_anchor_table = orig_aat


# ---------------------------------------------------------------- 结果工具

def outcome_rank(state: Optional[str], score: Optional[int]) -> int:
    """(状态, 分数) 的可比名次 —— 用来判「升级/降级」✓ ✓。

    未证明=0；部分满足/1,2,3 = 1,2,3；满足一律高于部分满足（+10）✓ ✓。
    """
    if state == "简历未证明" or score is None:
        return 0
    return score + (10 if state == "满足" else 0)


def fallback_branch(facts_row: Dict[str, Any]) -> str:
    """按锚定表分支顺序，给「为什么是 s=1」一个可读的名字 ✓ ✓。"""
    if not facts_row:
        return ""
    if facts_row.get("is_stale"):
        return "全部证据来自5年前"
    n = facts_row.get("hit_signal_count") or 0
    if n == 0:
        return "命中0项"
    if facts_row.get("any_3_to_5"):
        return "3–5年前(应为s=2)"
    if facts_row.get("role") == "旁观":
        return "旁观且无近期"
    if n == 1:
        return "命中1且无近期"
    return "命中≥2且无近期"


def variant_ids() -> List[str]:
    return [f"{c}@{r}" for c in VARIANTS for r in RULES]


# ---------------------------------------------------------------- 探针子类

class SoftProbe(probe_mod._Probe):
    """探针子类 —— 基线照旧记录，软素质要求再按 6 个变体重判 ✓ ✓。

    **对齐/判定/聚合走的都是原实现**（继承 `_Probe` 的 wrap_align / wrap_aggregate）；
    `wrap_judge` 在基线判定之后，对软素质要求把候选补丁装上去重判一遍，
    结果登记进 `self.alt` ⇒ 复用父类的 `rescore` / `rescore_raw` 出四数 ✓ ✓。
    """

    def __init__(self, soft_ids: Set[int]) -> None:
        super().__init__()
        self.soft_ids = soft_ids
        self.req_rules: Dict[str, Dict[str, bool]] = {}
        self.req_facts: Dict[str, Dict[str, Any]] = {}
        self.req_evidence: Dict[str, List[Dict[str, Any]]] = {}

    # ---- 软素质要求的观测（命中证据 + 锚点事实）----
    def _record_soft(self, requirement, evidences, kwargs) -> Dict[str, Any]:
        import app.services.judging as judging_mod
        from app.services.judging import compute_tier_from_matched, match_evidence

        matched = match_evidence(requirement, evidences)
        self.req_evidence[requirement.req_code] = [
            {
                "ev": m.evidence.ev_code,
                "quote": (m.evidence.raw_quote or "")[:90],
                "role": m.evidence.role,
                "source": m.evidence.source,
                "time": (m.evidence.time_range or {}).get("start_year"),
                "end": (m.evidence.time_range or {}).get("end_year"),
                "recent": bool((m.evidence.time_range or {}).get("recent_3y")),
                "hits": m.hit_signals,
            }
            for m in matched
        ]
        rsh = kwargs.get("required_signals_hit", 2)
        holder: Dict[str, Any] = {}
        orig_ca = judging_mod.compute_anchors

        def _rec(req, accepted, role):
            f = orig_ca(req, accepted, role)
            holder["facts"] = f
            return f

        judging_mod.compute_anchors = _rec
        try:
            compute_tier_from_matched(requirement, matched, rsh)
        finally:
            judging_mod.compute_anchors = orig_ca
        f = holder.get("facts")
        row: Dict[str, Any] = {}
        if f is not None:
            row = {
                "hit_signal_count": f.hit_signal_count,
                "role": f.role,
                "is_recent": f.is_recent,
                "is_stale": f.is_stale,
                "any_3_to_5": f.any_3_to_5,
                "has_time_info": f.has_time_info,
                "has_quant": f.has_quant,
                "scale_ok": f.scale_ok,
            }
            row["s1_branch"] = fallback_branch(row) if row["hit_signal_count"] else ""
        self.req_facts[requirement.req_code] = row
        return row

    # ---- 判定 ----
    def wrap_judge(self, orig):
        def wrapper(requirement, evidences, *a, **kw):
            out = orig(requirement, evidences, *a, **kw)
            rc = requirement.req_code
            self.actual[rc] = (out.state, out.score)
            self.gate_state[rc] = out.gate_state
            self.text[rc] = requirement.text
            self.is_gate[rc] = bool(getattr(requirement, "is_gate", False))

            # ⚠️ **规则 (a) 有一条防误伤** ✓ ✓ ——
            # 学历/学位/专业类要求有时会**错挂**到软素质标签上
            # （实测：「计算机相关专业」挂到「职业素养」）——
            # 那是对齐债，不是软素质要求 ⇒ 用生产的 `is_edu_like_requirement`
            # （与 B1 同一个判据，只读不写）把它们从规则 (a) 里剔掉 ✓ ✓。
            from app.services.anchors import is_edu_like_requirement
            tag_hit = (self.best_tag_id.get(rc) in self.soft_ids
                       and not is_edu_like_requirement(requirement))
            text_hit = is_soft_by_text(requirement.text or "")
            self.req_rules[rc] = {"tag": tag_hit, "text": text_hit}

            if tag_hit or text_hit:
                self._record_soft(requirement, evidences, kw)
                for rule, hit in self.req_rules[rc].items():
                    if not hit:
                        continue
                    for cand in VARIANTS:
                        with patched_judging(cand):
                            alt = orig(requirement, evidences, *a, **kw)
                        self.alt.setdefault(rc, {})[f"{cand}@{rule}"] = (
                            alt.state, alt.score, alt.gate_state,
                        )
            return out

        return wrapper


# ---------------------------------------------------------------- 校验

def validate_baseline(reqs: List[dict]) -> Tuple[bool, str]:
    """基线 vs 探针正本产物逐条校验（**只读**，不写 %TEMP%）✓ ✓。

    ⚠️ 与波 1 脚本的硬门不同：本脚本的四数**靠同进程基线**（候选 vs 基线
    同源可比），外部产物只是旁证 ⇒ 对不上**告警不拦跑**，结论里如实写 ✓ ✓。
    """
    from exp.measure_alignment_threshold import B4_REQS_PATH

    if not B4_REQS_PATH.exists():
        return False, f"找不到探针正本产物 {B4_REQS_PATH.name}（旁证跳过）"
    b4 = json.loads(B4_REQS_PATH.read_text(encoding="utf-8"))
    b4_map = {(r["组"], r["req_code"]): r for r in b4}
    my_map = {(r["组"], r["req_code"]): r for r in reqs}
    if set(b4_map) != set(my_map):
        return False, (f"要求集合不一致：正本 {len(b4_map)} 条 / 本次 {len(my_map)} 条"
                       f"（词表或缓存可能变了）")
    fields = ("state", "score", "挂上词表", "tag_id", "tag_name")
    diffs = []
    for k, b in b4_map.items():
        m = my_map[k]
        for f in fields:
            if b.get(f) != m.get(f):
                diffs.append(
                    f"{k[0]}/{k[1]}: {f} 正本={b.get(f)!r} 本次={m.get(f)!r}")
    if diffs:
        return False, f"逐条不一致 {len(diffs)} 处（前 5）：{'；'.join(diffs[:5])}"
    return True, f"基线与探针正本产物 {len(b4_map)} 条要求逐位一致 ✓"


# ---------------------------------------------------------------- 跑一遍

def run_pass(index, limit: int = 0) -> Tuple[List[dict], List[dict], List[str]]:
    """跑一遍 50 组 ⇒ (每组汇总, 每条要求记录, 跳过的组) ✓ ✓。"""
    from app.core.config import settings
    from app.db.database import SessionLocal
    from app.services import analysis as analysis_mod
    from app.services.llm import LLMClient
    from app.services.analysis import run_analysis, resume_hash
    from app.services.input_cache import load_jd_requirements, load_resume_evidences
    from app.services.structuring import jd_hash

    old_pimj = settings.PER_ITEM_MODEL_JUDGING
    settings.PER_ITEM_MODEL_JUDGING = False  # 纯计算路径 ⇒ 零模型调用 ✓ ✓

    manifest = json.loads(_read(str(MANIFEST_PATH)))
    manifest_dir = MANIFEST_PATH.resolve().parent
    inputs = manifest["inputs"][:limit] if limit else manifest["inputs"]
    vids = variant_ids()

    rows: List[dict] = []
    all_reqs: List[dict] = []
    skipped: List[str] = []
    try:
        for item in inputs:
            name = item["name"]
            jd_text = _read(_resolve(manifest_dir, item["jd"]))
            cv_text = _read(_resolve(manifest_dir, item["resume"]))

            s = SessionLocal()
            try:
                reqs = load_jd_requirements(s, jd_hash(jd_text))
                evs = load_resume_evidences(s, resume_hash(cv_text))
            finally:
                s.close()
            if not reqs or not evs:
                skipped.append(name)
                continue

            probe = SoftProbe(soft_ids=SOFT_TAG_IDS)
            probe._index = index
            orig_align = analysis_mod.align_requirements
            orig_judge = analysis_mod.judge_requirement
            orig_agg = analysis_mod.aggregate
            analysis_mod.align_requirements = probe.wrap_align(orig_align)
            analysis_mod.judge_requirement = probe.wrap_judge(orig_judge)
            analysis_mod.aggregate = probe.wrap_aggregate(orig_agg)
            try:
                result = run_analysis(
                    jd_text=jd_text, resume_text=cv_text, llm=LLMClient(),
                    index=index, alpha=0.0,
                    band_thresholds={"优秀": 80, "良好": 60, "一般": 40},
                    band_enabled=True, stability_enabled=False,
                    stored_requirements=reqs, stored_evidences=evs,
                )
            finally:
                analysis_mod.align_requirements = orig_align
                analysis_mod.judge_requirement = orig_judge
                analysis_mod.aggregate = orig_agg

            n_total = len(probe.actual)
            n_unproven = sum(1 for st, _ in probe.actual.values()
                             if st == "简历未证明")
            n_tag = sum(1 for r in probe.req_rules.values() if r["tag"])
            n_text = sum(1 for r in probe.req_rules.values() if r["text"])

            row: Dict[str, Any] = {
                "name": name,
                "要求数": n_total,
                "软素质_标签侧": n_tag,
                "软素质_文本侧": n_text,
                "未证明": n_unproven,
                "现状分数": result.aggregate.score if result.aggregate else None,
                "现状矩阵分": probe.rescore_raw("c"),
            }
            for vid in vids:
                row[f"{vid}_分数"] = probe.rescore(vid)
                row[f"{vid}_矩阵分"] = probe.rescore_raw(vid)
            rows.append(row)

            for rc, (st, sc) in probe.actual.items():
                det = dict(probe.req_detail.get(rc, {}))
                alts = probe.alt.get(rc) or {}
                det.update({
                    "组": name, "req_code": rc,
                    "state": st, "score": sc,
                    "is_gate": probe.is_gate.get(rc, False),
                    "gate_state": probe.gate_state.get(rc),
                    "软素质_标签侧": probe.req_rules.get(rc, {}).get("tag", False),
                    "软素质_文本侧": probe.req_rules.get(rc, {}).get("text", False),
                    "alts": {vid: list(v) for vid, v in alts.items()},
                })
                if rc in probe.req_facts:
                    det["facts"] = probe.req_facts[rc]
                if rc in probe.req_evidence:
                    det["evidence"] = probe.req_evidence[rc]
                all_reqs.append(det)

            changed = {
                vid: sum(1 for r in all_reqs[-len(probe.actual):]
                         if r["alts"].get(vid)
                         and tuple(r["alts"][vid][:2]) != (r["state"], r["score"]))
                for vid in vids
            }
            ch = "、".join(f"{vid.split('@')[0]}@{vid.split('@')[1]} {n}"
                           for vid, n in changed.items())
            print(f"[{name}] 要求 {n_total}（软素质 标签 {n_tag} / 文本 {n_text}）"
                  f" 未证明 {n_unproven} ⇒ 现状 {row['现状分数']}/{row['现状矩阵分']}"
                  f" 动 {ch}", flush=True)
    finally:
        settings.PER_ITEM_MODEL_JUDGING = old_pimj

    print(f"[基线] 有缓存并跑完的组：{len(rows)}　跳过：{len(skipped)}", flush=True)
    if skipped:
        print(f"[基线] 跳过：{skipped}", flush=True)
    return rows, all_reqs, skipped


# ---------------------------------------------------------------- 汇总

def totals(rows: List[dict], prefix: str) -> dict:
    """一张腿的四个数 + 两个一致率（`prefix=''` = 基线）✓ ✓。"""
    key_out = "现状分数" if not prefix else f"{prefix}分数"
    key_mx = "现状矩阵分" if not prefix else f"{prefix}矩阵分"
    un = sum(r["未证明"] for r in rows)
    scored_out = sum(1 for r in rows if r.get(key_out) is not None)
    scored_mx = sum(1 for r in rows if r.get(key_mx) is not None)
    return {
        "未证明": un,
        "出分组_对外": scored_out,
        "出分组_矩阵": scored_mx,
        "对外PRD": prd_agreement(rows, key_out),
        "矩阵PRD": prd_agreement(rows, key_mx),
    }


def build_flips(all_reqs: List[dict]) -> Dict[str, dict]:
    """每个变体的翻转审计 ✓ ✓ —— 分类同波 1 的 `flip_audit` 风格。"""
    out: Dict[str, dict] = {}
    for vid in variant_ids():
        upgrades: List[dict] = []
        downgrades: List[dict] = []
        lateral: List[dict] = []
        changed = 0
        for r in all_reqs:
            alt = r["alts"].get(vid)
            if not alt:
                continue
            new = (alt[0], alt[1])
            old = (r["state"], r["score"])
            if new == old:
                continue
            changed += 1
            item = {
                "组": r["组"], "req_code": r["req_code"], "text": r.get("text"),
                "tag_name": r.get("tag_name"), "is_gate": r.get("is_gate"),
                "旧": f"{old[0]}/{old[1]}", "新": f"{new[0]}/{new[1]}",
                "s1_branch": (r.get("facts") or {}).get("s1_branch", ""),
                "锚点": {k: v for k, v in (r.get("facts") or {}).items()
                        if k != "s1_branch"},
                "命中证据": r.get("evidence") or [],
            }
            if outcome_rank(*new) > outcome_rank(*old):
                upgrades.append(item)
            elif outcome_rank(*new) < outcome_rank(*old):
                downgrades.append(item)
            else:
                lateral.append(item)
        out[vid] = {
            "翻转条数": changed,
            "升级": len(upgrades),
            "降级": len(downgrades),
            "同级移动": len(lateral),
            "升级清单": upgrades,
            "降级清单": downgrades,
            "同级移动清单": lateral[:20],
        }
    return out


def fmt_prd(p: dict) -> str:
    rate = p["一致率"]
    return f"{rate:.3f} ({p['一致']}/{p['可比组数']})" if rate is not None else "—"


def walkthrough_follow(all_reqs: List[dict]) -> List[dict]:
    """走查「判得过严」案例在今天基线下的去向 + 各变体动不动它 ✓ ✓。"""
    rows = []
    for grp, text in WALKTHROUGH_STRICT:
        for r in all_reqs:
            if r["组"] == grp and r.get("text") == text:
                rows.append({
                    "组": grp, "text": text,
                    "基线": f"{r['state']}/{r['score']}",
                    "软素质_标签侧": r["软素质_标签侧"],
                    "软素质_文本侧": r["软素质_文本侧"],
                    "变体": {vid: f"{v[0]}/{v[1]}"
                            for vid, v in r["alts"].items()
                            if (v[0], v[1]) != (r["state"], r["score"])},
                })
                break
    return rows


RULE_FIELDS: Dict[str, str] = {"tag": "软素质_标签侧", "text": "软素质_文本侧"}


def rule_profile(all_reqs: List[dict], key: str) -> dict:
    """一条识别规则的画像：命中数 × 现状状态分布 ✓ ✓。"""
    hits = [r for r in all_reqs if r[RULE_FIELDS[key]]]
    dist: Dict[str, int] = {}
    for r in hits:
        k = f"{r['state']}/{r['score']}" if r["state"] != "简历未证明" else "简历未证明"
        dist[k] = dist.get(k, 0) + 1
    return {
        "命中条数": len(hits),
        "其中门槛项": sum(1 for r in hits if r.get("is_gate")),
        "其中挂不上词表": sum(1 for r in hits if not r.get("挂上词表")),
        "现状状态分布": dict(sorted(dist.items(), key=lambda kv: -kv[1])),
    }


# ---------------------------------------------------------------- 主流程

SOFT_TAG_IDS: Set[int] = set()


def main() -> int:
    global SOFT_TAG_IDS
    ap = argparse.ArgumentParser(description="波 3 软素质口径候选实测（零模型、零生产变化）")
    ap.add_argument("--limit", type=int, default=0, help="只跑前 N 组（冒烟用）")
    ap.add_argument("--out-dir", default=None,
                    help="产物目录（默认 = 系统临时目录下 wave3_cand/；"
                         "正式跑请指到仓库外目录，别写死盘符）")
    ap.add_argument("--skip-validate", action="store_true",
                    help="跳过基线 vs 探针正本的旁证校验")
    args = ap.parse_args()

    out_dir = Path(args.out_dir) if args.out_dir else (
        Path(tempfile.gettempdir()) / "wave3_cand"
    )
    out_dir.mkdir(parents=True, exist_ok=True)

    from app.core.config import settings
    from app.db.database import SessionLocal
    from app.services.vocabulary_loader import load_index

    db = SessionLocal()
    try:
        index = load_index(db, with_vectors=False)
    finally:
        db.close()
    SOFT_TAG_IDS = soft_tag_ids(index)
    print(f"词表条目 {len(index)}；软素质标签（规则 a）：{len(SOFT_TAG_IDS)} 条",
          flush=True)

    rows, all_reqs, skipped = run_pass(index, limit=args.limit)
    vids = variant_ids()

    if len({r["name"] for r in rows}) != len(rows):
        print("组名重复 —— 不可比，中止", flush=True)
        return 2

    base = totals(rows, "")
    var_totals = {vid: totals(rows, f"{vid}_") for vid in vids}
    flips = build_flips(all_reqs)
    wt = walkthrough_follow(all_reqs)
    profiles = {rule: rule_profile(all_reqs, rule) for rule in RULES}

    ok, msg = (True, "跳过校验") if args.skip_validate else validate_baseline(all_reqs)

    # ---- 控制台报告 ----
    print(flush=True)
    print("=" * 76, flush=True)
    print(f"基线旁证（vs 探针正本）：{msg}", flush=True)
    print(f"识别规则画像：", flush=True)
    for rule, p in profiles.items():
        print(f"  ({rule}) {RULES[rule]}：命中 {p['命中条数']} 条"
              f"（门槛 {p['其中门槛项']} / 挂不上 {p['其中挂不上词表']}）"
              f" 现状分布 {p['现状状态分布']}", flush=True)
    print("-" * 76, flush=True)
    print(f"基线: 未证明 {base['未证明']} ｜ 出分组 对外 {base['出分组_对外']}"
          f" / 矩阵 {base['出分组_矩阵']}"
          f" ｜ 对外 PRD {fmt_prd(base['对外PRD'])}"
          f" ｜ 矩阵 PRD {fmt_prd(base['矩阵PRD'])}", flush=True)
    for vid in vids:
        t = var_totals[vid]
        f = flips[vid]
        print(f"{vid}: 未证明 {t['未证明']}（{t['未证明'] - base['未证明']:+d}）"
              f" ｜ 出分组 {t['出分组_对外']}（矩阵 {t['出分组_矩阵']}）"
              f" ｜ 对外 PRD {fmt_prd(t['对外PRD'])}"
              f" ｜ 矩阵 PRD {fmt_prd(t['矩阵PRD'])}"
              f" ｜ 翻转 {f['翻转条数']}（升 {f['升级']} / 降 {f['降级']}"
              f" / 同级 {f['同级移动']}）", flush=True)
    print("-" * 76, flush=True)
    print(f"走查「判得过严」案例去向：", flush=True)
    for w in wt:
        print(f"  [{w['组'][:24]}] {w['text'][:20]} 基线 {w['基线']}"
              f"（标签侧 {w['软素质_标签侧']} / 文本侧 {w['软素质_文本侧']}）"
              f" 变体 {w['变体'] or '——'}", flush=True)

    # ---- 落盘 ----
    out = {
        "基线": base,
        "基线旁证": msg,
        "识别规则": {r: {"说明": RULES[r], **profiles[r]} for r in RULES},
        "候选": {vid: {"说明": VARIANTS[vid.split('@')[0]],
                       **var_totals[vid], **flips[vid]} for vid in vids},
        "走查案例去向": wt,
        "rows": rows,
        "skipped": skipped,
    }
    out_path = out_dir / "wave3_cand_summary.json"
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=1),
                        encoding="utf-8")
    flip_path = out_dir / "wave3_cand_flips.json"
    flip_path.write_text(json.dumps(
        {"flips": flips, "reqs": all_reqs}, ensure_ascii=False, indent=1),
        encoding="utf-8")

    # 审计 MD：每个变体的升级清单（带证据原文），供人工审「放宽=放水」✓ ✓
    lines: List[str] = ["# 波 3 候选升级抽核清单\n",
                        f"> 基线旁证：{msg}\n"]
    for vid in vids:
        ups = flips[vid]["升级清单"]
        lines.append(f"\n## {vid} —— {VARIANTS[vid.split('@')[0]]}\n")
        lines.append(f"升级 {len(ups)} 条（每条的前 2 条命中证据原文如下）\n")
        for u in ups:
            lines.append(f"- [{u['组']}] {u['text']}（{u['tag_name']}）"
                         f" {u['旧']} → {u['新']}"
                         f"{' [门槛]' if u['is_gate'] else ''}"
                         f" 分支={u['s1_branch'] or '?'}")
            for ev in (u["命中证据"] or [])[:2]:
                lines.append(f"    - {ev['ev']} {ev['role']}"
                             f" {ev['time'] or '?'}–{ev['end'] or '?'}"
                             f"{' 近期' if ev['recent'] else ''}"
                             f"｜{ev['quote']}")
    audit_path = out_dir / "wave3_cand_audit.md"
    audit_path.write_text("\n".join(lines), encoding="utf-8")

    print(flush=True)
    print(f"汇总已写入 {out_path}", flush=True)
    print(f"翻转明细已写入 {flip_path}", flush=True)
    print(f"升级抽核清单已写入 {audit_path}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
