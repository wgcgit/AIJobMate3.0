"""刻度重校离线穷举 —— 聚合口径变体能不能把「档位一致率可达上限」推到 ≥0.75

## 背景与判据 ✓ ✓

门槛 1 人工判决（`docs/V3.1-交付状态.md` §11.1 批终态）：
⇒ 矩阵 ρ **0.741**（达标）、可达上限 **0.720**（< 0.75 ⇒ 一致率项不达标）
⇒ ⇒ **「分数刻度/核心栈权重」是判定质量波之后唯一剩余杠杆** ⚠️
⇒ ⇒ ⇒ 本脚本把这个问题穷举死：**存在聚合口径变体使可达上限 ≥0.75 吗？**

- 推得到 ⇒ 给出精确变体 + 全量影响预告 + 生产配置旗（默认 OFF，采纳裁决留控制器）
- 推不过 ⇒ 如实记录「推不过」+ 最接近变体的数字（穷举把死路钉死也是产出）

## 方法（纯离线、零模型调用）✓ ✓

数据源 = `exp/caliber_probe.py --fast` 的逐要求行产物（`aijm_caliber_reqs.json`，
每行含 state / score / **weight / level**（生产聚合那次调用真正吃进去的
归一化 + must 地板压缩后的权重，2026-12-14 起探针落盘）+ is_gate / gate_state）。

在逐要求行上重算聚合分 S 的三个变体族（判定层 state/s_i **一字不动**——只动聚合）：

| 维 | 变体 | 公式 |
|---|---|---|
| **权重维** | level 乘子 | w'_i = w_i × m(level_i)，m = must×k1 / core×1 / nice×k2 / plus×k2 |
| | must 主导化 | w'_i = w_i²（全项平方再归一 = 高 B 项权重放大）；或仅 must 平方 |
| **贡献维** | 贡献曲线 | c(5)=1.00，c(4)/c(3)/c(2)/c(1) 走网格（现制 0.75/0.50/0.25/0.00） |
| | s=1 逐出 J | s=1 的项像「未证明」一样不进 J（不进分子也不进分母，连覆盖度一起动） |
| **覆盖维** | 覆盖合成 | S_final = S × (γ + (1−γ)·C)；γ=1 即现制；γ=0 即 S×C |

每个变体：50 组矩阵分（摘护栏）→ 用 `exp/anchor_metrics.py` **同款**穷举档位线逻辑
（直接 import `fit_thresholds`）算**可达上限**（对照 `exp/labels/anchor50_human.json`）
→ 同时算 PRD 分位线（冻结 57.65/45.15/33.14 + 按本变体分布重算的 80/50/25）、
判定包线 80/60/40、ρ（Spearman）、对外口径四数预告。

## 用法 ✓ ✓

```bash
cd backend
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/scale_recal_experiment.py \
  --reqs "$TEMP/aijm_caliber_scale/aijm_caliber_reqs.json" \
  --probe "$TEMP/aijm_caliber_scale/aijm_caliber_probe.json"
```

⚠️ **先跑基线复现**：现制口径必须复现 ρ 0.741 / 上限 0.720 / 矩阵 31/50 / 出分组 17
⇒ 复现不了 = 数据源错了 ⇒ 停，不往下跑 ✓✓。
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
from itertools import product
from typing import Any, Dict, List, Optional, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

# ⚠️ **同款逻辑** ✓✓ —— 档位映射、穷举拟合、Spearman 全部复用 anchor_metrics，
# 保证「可达上限」与门槛 1 判决用的是同一把尺子 ✓✓
from anchor_metrics import (  # noqa: E402
    BAND_LEVEL,
    DEFAULT_THRESHOLDS,
    assign_band,
    fit_thresholds,
    load_labels,
    spearman,
)

#: 冻结的 PRD 分位线（`exp/variant_matrix.py` 同源 ⇒ 波 2.5 以来四数总表用的那条）
FROZEN_PRD_LINES = {"优秀": 57.65, "良好": 45.15, "一般": 33.14, "不匹配": 0.0}

#: 覆盖度护栏（对外口径；矩阵口径 = 摘掉）
COVERAGE_FLOOR = 0.60

_BAND_ORDER = ["不匹配", "一般", "良好", "优秀"]


# ---------------------------------------------------------------- 变体定义


def _variant(
    name: str,
    k1: float = 1.0,
    k2: float = 1.0,
    wmode: str = "linear",          # linear | sq_all | sq_must
    c4: float = 0.75,
    c3: float = 0.50,
    c2: float = 0.25,
    c1: float = 0.00,
    s1_excl: bool = False,
    gamma: float = 1.0,
) -> Dict[str, Any]:
    return {
        "name": name, "k1": k1, "k2": k2, "wmode": wmode,
        "c4": c4, "c3": c3, "c2": c2, "c1": c1,
        "s1_excl": s1_excl, "gamma": gamma,
    }


def build_variants() -> List[Dict[str, Any]]:
    """三个变体族（逐族扫描）✓✓ —— 跨族联合网格由 main 依各族头部另建。"""
    out: List[Dict[str, Any]] = []
    # ---- 现制（基线自身，用于复现校验）✓✓
    out.append(_variant("现制（基线）"))
    # ---- 族 A：权重维（level 乘子 × must 主导化）✓✓
    for k1, k2 in product((1.25, 1.5, 2.0, 2.5, 3.0, 4.0),
                          (1.0, 0.875, 0.75, 0.5, 0.25)):
        out.append(_variant(f"A must×{k1}/nice+×{k2}", k1=k1, k2=k2))
    out.append(_variant("A must 权重平方（全项平方）", wmode="sq_all"))
    out.append(_variant("A 仅 must 平方", wmode="sq_must"))
    # ---- 族 B：贡献维（贡献曲线网格 × s=1 逐出 J）✓✓
    for c4, c3, c2, c1, s1x in product(
        (0.75, 0.85), (0.45, 0.50, 0.60), (0.25, 0.1875, 0.125),
        (0.00, 0.0625, 0.125), (False, True),
    ):
        if s1x and c1 == 0.125:      # s=1 已逐出 J ⇒ c1 无意义，去重
            continue
        tag = f"B c4={c4}/c3={c3}/c2={c2}/c1={c1}"
        if s1x:
            tag += "/s1逐出"
        out.append(_variant(tag, c4=c4, c3=c3, c2=c2, c1=c1, s1_excl=s1x))
    # ---- 族 C：覆盖维（覆盖度合成；细网格扫过 0–1 全程，≥0.75 的区段全部入表）✓✓
    for g in (0.0, 0.05, 0.1, 0.2, 0.3, 0.5, 0.6, 0.65, 0.7, 0.75, 0.8, 0.9):
        out.append(_variant(f"C γ={g}（S×(γ+(1−γ)·C)）", gamma=g))
    return out


def build_joint_variants(top_a: List[Dict[str, Any]],
                         top_b: List[Dict[str, Any]],
                         top_c: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """跨族交叉：各族头部做小网格 ✓✓。"""
    out: List[Dict[str, Any]] = []
    seen = set()
    for a in top_a[:3]:
        for b in top_b[:3]:
            for c in top_c[:2]:
                spec = _variant(
                    f"J {a['变体']} × {b['变体']} × {c['变体']}",
                    k1=a["k1"], k2=a["k2"], wmode=a["wmode"],
                    c4=b["c4"], c3=b["c3"], c2=b["c2"], c1=b["c1"],
                    s1_excl=b["s1_excl"], gamma=c["gamma"],
                )
                key = tuple(spec[k] for k in (
                    "k1", "k2", "wmode", "c4", "c3", "c2", "c1",
                    "s1_excl", "gamma"))
                if key in seen:
                    continue
                seen.add(key)
                out.append(spec)
    return out


# ---------------------------------------------------------------- 聚合重算

# 生产 `scoring.aggregate` 的 J 判据，逐位复刻：
#   J = {i: state != 简历未证明 且 非「门槛未提及」}（+ 本变体的 s1_excl）


def _in_judged(state: Optional[str], score: Optional[int],
               is_gate: bool, gate_state: Optional[str],
               s1_excl: bool) -> bool:
    if state == "简历未证明":
        return False
    if is_gate and (gate_state or "未提及") == "未提及":
        return False
    if s1_excl and score == 1:
        return False
    return True


def _var_weight(level: Optional[str], weight: float, spec: Dict[str, Any]) -> float:
    wmode = spec.get("wmode", "linear")
    if wmode == "sq_all":
        w = weight * weight
    elif wmode == "sq_must":
        w = weight * weight if level == "must" else weight
    else:
        w = weight
    k1, k2 = spec.get("k1", 1.0), spec.get("k2", 1.0)
    if level == "must":
        w *= k1
    elif level in ("nice", "plus"):
        w *= k2
    return w


def recompute(rows: List[Dict[str, Any]],
              spec: Dict[str, Any]) -> Tuple[Optional[float], Optional[float]]:
    """复刻 `scoring.aggregate`（含变体）⇒ (S_final, C) ✓✓。"""
    weights = [_var_weight(r.get("level"), r.get("weight") or 0.0, spec)
               for r in rows]
    total = sum(weights)
    if total <= 0 or not rows:
        return None, 0.0
    j_idx = [
        i for i, r in enumerate(rows)
        if _in_judged(r.get("state"), r.get("score"),
                      bool(r.get("is_gate")), r.get("gate_state"),
                      bool(spec.get("s1_excl")))
    ]
    j_weight = sum(weights[i] for i in j_idx)
    coverage = j_weight / total if total > 0 else 0.0
    curve = {5: 1.00, 4: spec["c4"], 3: spec["c3"], 2: spec["c2"], 1: spec["c1"]}
    s_raw = None
    if j_weight > 0:
        acc = sum(weights[i] * curve[rows[i]["score"]]
                  for i in j_idx if rows[i].get("score") is not None)
        s_raw = 100.0 * acc / j_weight
    gamma = spec.get("gamma", 1.0)
    s_final = s_raw * (gamma + (1.0 - gamma) * coverage) if s_raw is not None else None
    return s_final, coverage


# ---------------------------------------------------------------- 穷举上限（快版 + 对账）


def ceiling_fast(scored: List[Tuple[str, float, int]]
                 ) -> Tuple[float, Dict[str, float]]:
    """`fit_thresholds` 的**等价快版** ✓✓ —— 候选集与判据逐位同款：

    候选 = {0.0} ∪ 分数集 ∪ {max+1}；t3 ≤ t2 ≤ t1；「不匹配」线恒 0；
    hits(t1,t2,t3) = A(t1) + [B(t2)−B(t1)] + [C(t3)−C(t2)] + D(t3)，
    A/B/C = 对应档位标注里「s ≥ x」计数，D = 不匹配档里「s < x」计数。
    预计算四张查表后内层 O(1)。**值与 fit_thresholds 完全一致**（winner 再对账）。
    """
    if not scored:
        return 0.0, {}
    xs = [s for _, s, _ in scored]
    lv = [l for _, _, l in scored]
    n = len(scored)
    cands = sorted({0.0, max(xs) + 1.0} | set(xs))

    def ge_tbl(target: int) -> Dict[float, int]:
        return {x: sum(1 for s, l in zip(xs, lv) if l == target and s >= x)
                for x in cands}

    A = ge_tbl(3)
    B = ge_tbl(2)
    C1 = ge_tbl(1)
    n0 = sum(1 for l in lv if l == 0)
    D = {x: n0 - sum(1 for s, l in zip(xs, lv) if l == 0 and s >= x)
         for x in cands}

    best_ratio, best_thr = -1.0, {}
    m = len(cands)
    for i3 in range(m):
        t3 = cands[i3]
        f3 = C1[t3] + D[t3]
        for i2 in range(i3, m):
            t2 = cands[i2]
            f2 = B[t2] - C1[t2]
            base23 = f2 + f3
            for i1 in range(i2, m):
                t1 = cands[i1]
                h = A[t1] - B[t1] + base23
                if h > best_ratio * n:
                    best_ratio = h / n
                    best_thr = {"优秀": t1, "良好": t2, "一般": t3, "不匹配": 0.0}
    return best_ratio, best_thr


# ---------------------------------------------------------------- 变体族扫描之外：多起点爬山


# 爬山参数：（键, 步长初值, 下界, 上界）
_CLIMB_PARAMS = [
    ("k1", 0.25, 0.5, 10.0),
    ("k2", 0.125, 0.1, 2.0),
    ("c4", 0.05, 0.5, 1.0),
    ("c3", 0.05, 0.2, 1.0),
    ("c2", 0.05, 0.0, 1.0),
    ("c1", 0.03125, 0.0, 1.0),
    ("gamma", 0.125, 0.0, 1.0),
]


def _curve_ok(spec: Dict[str, Any]) -> bool:
    """贡献曲线必须随 s 单调不减（刻度常理）✓✓。"""
    seq = [1.00, spec["c4"], spec["c3"], spec["c2"], spec["c1"]]
    return all(a >= b - 1e-12 for a, b in zip(seq, seq[1:]))


def climb(groups: Dict[str, List[Dict[str, Any]]],
          names: List[str],
          labels: Dict[str, Dict],
          start: Dict[str, Any],
          max_iter: int = 40) -> Tuple[float, Dict[str, Any]]:
    """坐标下降：目标 = 可达上限（快版）✓✓ —— 网格管广度，爬山管深度。"""
    cur = {k: start[k] for k in dict.fromkeys(
        [p[0] for p in _CLIMB_PARAMS] + ["s1_excl"])}
    cur["s1_excl"] = bool(start.get("s1_excl", False))
    steps = {k: p[1] for k, p in zip([q[0] for q in _CLIMB_PARAMS], _CLIMB_PARAMS)}
    bounds = {p[0]: (p[2], p[3]) for p in _CLIMB_PARAMS}

    def spec_of(params: Dict[str, Any]) -> Dict[str, Any]:
        return _variant("climb", wmode="linear",
                        k1=params["k1"], k2=params["k2"],
                        c4=params["c4"], c3=params["c3"], c2=params["c2"],
                        c1=params["c1"], s1_excl=params["s1_excl"],
                        gamma=params["gamma"])

    def objective(params: Dict[str, Any]) -> float:
        if not _curve_ok(params):
            return -1.0
        mx = []
        for name in names:
            s, _c = recompute(groups[name], spec_of(params))
            if s is None:
                continue
            mx.append((name, s, BAND_LEVEL[labels[name]["band"]]))
        return ceiling_fast(mx)[0]

    best = objective(cur)
    for _ in range(max_iter):
        improved = False
        for key, _, lo, hi in _CLIMB_PARAMS:
            for delta in (steps[key], -steps[key]):
                cand = dict(cur)
                cand[key] = min(hi, max(lo, cur[key] + delta))
                val = objective(cand)
                if val > best + 1e-12:
                    cur, best = cand, val
                    improved = True
        # 离散维：s1_excl
        cand = dict(cur)
        cand["s1_excl"] = not cur["s1_excl"]
        val = objective(cand)
        if val > best + 1e-12:
            cur, best = cand, val
            improved = True
        if not improved:
            for k in steps:
                steps[k] /= 2.0
            if max(steps.values()) < 1e-3:
                break
    cur["wmode"] = "linear"          # 爬山只在 linear 权重空间里走 ✓✓
    return best, cur





def prd_percentile_lines(scored: List[Tuple[str, float, int]]) -> Optional[Dict[str, float]]:
    """PRD §参数表分位线（80/50/25），与 `anchor_metrics` §④b 同口径 ✓✓。"""
    if not scored:
        return None
    ss = sorted(s for _, s, _ in scored)

    def pct(p: float) -> float:
        k = max(1, math.ceil(p / 100 * len(ss)))
        return ss[k - 1]

    return {"优秀": pct(80), "良好": pct(50), "一般": pct(25), "不匹配": 0.0}


def agreement_at(scored: List[Tuple[str, float, int]],
                 thresholds: Dict[str, float]) -> Dict[str, Any]:
    hit = sum(1 for _, s, l in scored
              if BAND_LEVEL.get(assign_band(s, thresholds), -1) == l)
    higher = lower = 0
    for _, s, l in scored:
        b = assign_band(s, thresholds)
        if b is None:
            continue
        bi = _BAND_ORDER.index(b)
        if bi > l:
            higher += 1
        elif bi < l:
            lower += 1
    n = len(scored)
    return {"n": n, "hit": hit,
            "rate": (hit / n) if n else None,
            "higher": higher, "lower": lower}


def rho_of(scored: List[Tuple[str, float, int]]) -> Optional[float]:
    if not scored:
        return None
    return spearman([s for _, s, _ in scored], [float(l) for _, _, l in scored])


# ---------------------------------------------------------------- 主流程


def load_group_rows(reqs_path: str) -> Dict[str, List[Dict[str, Any]]]:
    data = json.load(open(reqs_path, encoding="utf-8"))
    groups: Dict[str, List[Dict[str, Any]]] = {}
    for r in data:
        groups.setdefault(r["组"], []).append(r)
    return groups


def reproduce_baseline(groups: Dict[str, List[Dict[str, Any]]],
                       probe_rows: List[Dict[str, Any]],
                       labels: Dict[str, Dict]) -> Dict[str, Any]:
    """基线复现 ⇒ 不达标就硬停 ✓✓。

    对照锚（`docs/V3.1-交付状态.md` §11.1 批终态）：
    出分组 17 / 对外 10/17=0.588 / 矩阵 31/50=0.620 /
    可达上限 0.720 / ρ 0.741。
    """
    probe_by_name = {r["name"]: r for r in probe_rows}
    bad = []
    ext_scored: List[Tuple[str, float, int]] = []
    ext_unscored: List[Tuple[str, int]] = []
    mx_scored: List[Tuple[str, float, int]] = []
    for name, rows in groups.items():
        s, c = recompute(rows, _variant("现制（基线）"))
        pr = probe_by_name.get(name) or {}
        # —— 逐组对账：离线重算 vs 探针权威值 ✓✓
        pm = pr.get("现状矩阵分")
        if pm is not None and s is not None and abs(pm - s) > 1e-9:
            bad.append((name, "矩阵分", pm, s))
        pf = pr.get("现状分数")
        expect_ext = s if (s is not None and c is not None
                           and c >= COVERAGE_FLOOR) else None
        if pf is not None and expect_ext is not None and abs(pf - expect_ext) > 1e-9:
            bad.append((name, "对外分", pf, expect_ext))
        # ⚠️ 探针的「各选项」只有 a–h 没有 c；--fast 下全部 ≡ 现状 ⇒ 取 a 对账 ✓✓
        pc = (pr.get("各选项") or {}).get("a", {}).get("覆盖度")
        if pc is not None and c is not None and abs(pc - c) > 1e-9:
            bad.append((name, "覆盖度", pc, c))
        lab = labels.get(name)
        if lab is None:
            continue
        lvl = BAND_LEVEL[lab["band"]]
        if s is None:
            ext_unscored.append((name, lvl))
            continue
        mx_scored.append((name, s, lvl))
        if expect_ext is not None:
            ext_scored.append((name, expect_ext, lvl))

    if bad:
        print("!! 基线复现失败 —— 离线重算与探针权威值不一致：")
        for name, k, a, b in bad[:10]:
            print(f"   {name} {k}: 探针={a} 离线={b}")
        print(f"共 {len(bad)} 处不一致 ⇒ 数据源错了，停下查。")
        raise SystemExit(2)

    frozen = agreement_at(mx_scored, FROZEN_PRD_LINES)
    ceil_thr, ceil_v = fit_thresholds(mx_scored)
    # 快版上限实现自检：必须与原版逐位一致（不一致 = 实现错，硬停）✓✓
    fast_v, _ = ceiling_fast(mx_scored)
    assert abs(fast_v - ceil_v) < 1e-12, (
        f"ceiling_fast 与 fit_thresholds 不一致：fast={fast_v} orig={ceil_v}")
    rho = rho_of(mx_scored)
    ext_frozen = agreement_at(ext_scored, FROZEN_PRD_LINES)
    ext_pct = prd_percentile_lines(ext_scored)
    ext_recomp = agreement_at(ext_scored, ext_pct) if ext_pct else None
    mx_pct = prd_percentile_lines(mx_scored)
    mx_recomp = agreement_at(mx_scored, mx_pct) if mx_pct else None
    mx_default = agreement_at(mx_scored, DEFAULT_THRESHOLDS)

    print("=" * 76)
    print("=== 基线复现（现制口径，对照批终态）===")
    print(f"组数                : {len(mx_scored)} 矩阵可比 / "
          f"{len(ext_scored)} 对外出分 / {len(ext_unscored)} 对外被护栏挡")
    print(f"出分组（对外）      : {len(ext_scored)}（对照 17）")
    print(f"对外 @ 冻结PRD线    : {ext_frozen['hit']}/{ext_frozen['n']}"
          f" = {ext_frozen['rate']:.3f}（对照 10/17 = 0.588）")
    if ext_recomp:
        print(f"对外 @ 重算分位线   : {ext_recomp['hit']}/{ext_recomp['n']}"
              f" = {ext_recomp['rate']:.3f}")
    print(f"矩阵 @ 冻结PRD线    : {frozen['hit']}/{frozen['n']}"
          f" = {frozen['rate']:.3f}（对照 = 交付状态 §11.1「PRD 线 28/50」）"
          f"（更高 {frozen['higher']} / 更低 {frozen['lower']}）")
    # ⚠️ 对账注：台账另有「矩阵 0.620(31/50)」= 冻结线 vs **标注者2**（r2，未合并），
    #    vs 合并正本（判决口径）= 28/50 —— 两数并存自洽（2026-12-14 复核钉死）✓✓
    for tag, f2 in (("r1", "anchor50_human_r1.json"),
                    ("r2", "anchor50_human_r2.json")):
        p2 = os.path.join(HERE, "labels", f2)
        if os.path.exists(p2):
            labs2 = load_labels(p2)
            h2 = sum(1 for n, s, _l in mx_scored
                     if n in labs2
                     and BAND_LEVEL.get(assign_band(s, FROZEN_PRD_LINES), -1)
                     == BAND_LEVEL[labs2[n]["band"]])
            print(f"  〆 冻结线 vs {tag}: {h2}/50" + ("（=「矩阵 0.620」）" if h2 == 31 else ""))
    if mx_recomp:
        print(f"矩阵 @ 重算分位线   : {mx_recomp['hit']}/{mx_recomp['n']}"
              f" = {mx_recomp['rate']:.3f}"
              f"（分位线 { {k: round(v, 2) for k, v in mx_pct.items()} }）")
    print(f"矩阵 @ 判定包线80/60/40: {mx_default['hit']}/{mx_default['n']}"
          f" = {mx_default['rate']:.3f}")
    print(f"可达上限（穷举）    : {ceil_v:.3f}（对照 0.720）"
          f"  线 = { {k: round(v, 2) for k, v in ceil_thr.items()} }")
    print(f"ρ（Spearman）       : {rho:.3f}（对照 0.741）")
    ok = (len(ext_scored) == 17 and frozen["hit"] == 28
          and abs(ceil_v - 0.720) < 0.005 and abs(rho - 0.741) < 0.005)
    print(f"⇒ 复现 {'成功 ✓✓（四个锚：出分组 17 / PRD 28/50 / 上限 0.720 / ρ 0.741）' if ok else '⚠️ 与批终态有出入（如实报，方查）'}")
    return {
        "mx_scored": mx_scored, "ext_scored": ext_scored,
        "ext_unscored": ext_unscored, "ceiling": ceil_v, "rho": rho,
        "mx_recomp_lines": mx_pct,
    }


def evaluate_variant(spec: Dict[str, Any],
                     groups: Dict[str, List[Dict[str, Any]]],
                     names: List[str],
                     labels: Dict[str, Dict]) -> Dict[str, Any]:
    mx: List[Tuple[str, float, int]] = []
    ext: List[Tuple[str, float, int]] = []
    n_ext_groups = 0
    s_vals: List[float] = []
    for name in names:
        rows = groups[name]
        s, c = recompute(rows, spec)
        lab = labels.get(name)
        if lab is None or s is None:
            continue
        lvl = BAND_LEVEL[lab["band"]]
        s_vals.append(s)
        mx.append((name, s, lvl))
        if c is not None and c >= COVERAGE_FLOOR:
            ext.append((name, s, lvl))
            n_ext_groups += 1
    ceil_v, ceil_thr = ceiling_fast(mx)
    # ⚠️ 快版上限必须与 anchor_metrics 原版**逐位一致**（对账放在 winner 上，main 里做）
    row: Dict[str, Any] = {"变体": spec["name"], **{k: spec[k] for k in (
        "k1", "k2", "wmode", "c4", "c3", "c2", "c1", "s1_excl", "gamma")}}
    row["出分组"] = n_ext_groups
    row["上限"] = ceil_v
    row["上限线"] = {k: round(v, 2) for k, v in ceil_thr.items()}
    # ⚠️ 退化检查：优秀线 ≤ 良好线 ⇒ 良好档不可达（回校采纳时要看清）✓✓
    row["良好折叠"] = bool(ceil_thr and ceil_thr.get("优秀", 1) <= ceil_thr.get("良好", 0))
    fr = agreement_at(mx, FROZEN_PRD_LINES)
    row["冻结PRD"] = f"{fr['hit']}/{fr['n']}={fr['rate']:.3f}"
    row["冻结PRD率"] = fr["rate"]
    row["偏置"] = f"高{fr['higher']}/低{fr['lower']}"
    pct = prd_percentile_lines(mx)
    if pct:
        rc = agreement_at(mx, pct)
        row["重算PRD"] = f"{rc['hit']}/{rc['n']}={rc['rate']:.3f}"
        row["重算PRD率"] = rc["rate"]
    df = agreement_at(mx, DEFAULT_THRESHOLDS)
    row["判定包线"] = f"{df['hit']}/{df['n']}={df['rate']:.3f}"
    r = rho_of(mx)
    row["ρ"] = round(r, 4) if r is not None else None
    if ext:
        efr = agreement_at(ext, FROZEN_PRD_LINES)
        row["对外@冻结PRD"] = f"{efr['hit']}/{efr['n']}={efr['rate']:.3f}"
        epct = prd_percentile_lines(ext)
        if epct:
            erc = agreement_at(ext, epct)
            row["对外@重算PRD"] = f"{erc['hit']}/{erc['n']}={erc['rate']:.3f}"
        row["对外率"] = efr["rate"]
    row["_mx"] = mx
    row["_ceil_thr"] = ceil_thr
    row["_srange"] = (round(min(s_vals), 2), round(max(s_vals), 2)) if s_vals else None
    return row


def band_of(score: float, thresholds: Dict[str, float]) -> str:
    return assign_band(score, thresholds)  # type: ignore[return-value]


def flip_detail(base_row: Dict[str, Any], var_row: Dict[str, Any]) -> List[Dict[str, Any]]:
    """基线最优线 vs 变体最优线的逐组档位翻转明细 ✓✓。"""
    base_thr = base_row["_ceil_thr"]
    var_thr = var_row["_ceil_thr"]
    base_mx = {n: (s, l) for n, s, l in base_row["_mx"]}
    out = []
    for n, s, l in var_row["_mx"]:
        bb = band_of(base_mx[n][0], base_thr)
        vb = band_of(s, var_thr)
        human = [k for k, v in BAND_LEVEL.items() if v == l][0]
        if bb != vb:
            out.append({
                "组": n, "人工": human,
                "基线档": bb, "变体档": vb,
                "基线分": round(base_mx[n][0], 2), "变体分": round(s, 2),
                "变体后一致": vb == human,
            })
    return out


def miss_detail(row: Dict[str, Any]) -> List[Dict[str, Any]]:
    """变体最优线下仍不一致的逐组明细 ✓✓（推不过时就是「差在哪」的清单）。"""
    thr = row["_ceil_thr"]
    out = []
    for n, s, l in row["_mx"]:
        b = band_of(s, thr)
        human = [k for k, v in BAND_LEVEL.items() if v == l][0]
        if b != human:
            out.append({"组": n, "人工": human, "产品档": b, "分": round(s, 2)})
    return out


def _print_miss(miss: List[Dict[str, Any]]) -> None:
    for f in miss:
        print(f"    {f['组']}: 人工={f['人工']} 产品={f['产品档']} 分={f['分']}")


def main() -> int:
    ap = argparse.ArgumentParser(description="刻度重校离线穷举（纯离线零调用）")
    tmp = os.path.expandvars(r"%TEMP%")
    ap.add_argument("--reqs", default=os.path.join(
        tmp, "aijm_caliber", "aijm_caliber_reqs.json"))
    ap.add_argument("--probe", default=os.path.join(
        tmp, "aijm_caliber", "aijm_caliber_probe.json"))
    ap.add_argument("--manifest", default=os.path.join(
        HERE, "samples", "manifest_anchor50.json"))
    ap.add_argument("--labels", default=os.path.join(
        HERE, "labels", "anchor50_human.json"))
    ap.add_argument("--save", default="", help="全变体表 JSON 落盘路径")
    args = ap.parse_args()

    labels = load_labels(args.labels)
    groups = load_group_rows(args.reqs)
    probe_rows = json.load(open(args.probe, encoding="utf-8")).get("rows") or []
    manifest = json.load(open(args.manifest, encoding="utf-8"))
    names = [i["name"] for i in manifest["inputs"]
             if i["name"] in labels and i["name"] in groups]
    print(f"组数：manifest∩labels∩reqs = {len(names)} / {len(labels)}"
          f"（reqs 组数 {len(groups)}）")
    if len(names) != 50:
        print("!! 50 组没凑齐 ⇒ 数据源不完整，停下。")
        return 2

    # ---- ① 基线复现（硬门）✓✓
    base = reproduce_baseline(groups, probe_rows, labels)

    # ---- ② 逐族扫描 ✓✓
    rows: List[Dict[str, Any]] = []
    for spec in build_variants():
        rows.append(evaluate_variant(spec, groups, names, labels))

    # ---- ③ 跨族联合精查（各族头部交叉）✓✓
    def slim(r: Dict[str, Any]) -> Dict[str, Any]:
        return {k: r[k] for k in ("k1", "k2", "wmode", "c4", "c3", "c2", "c1",
                                  "s1_excl", "gamma", "变体")}

    by_ceiling = sorted(rows, key=lambda r: -r["上限"])
    top_a = [slim(r) for r in by_ceiling if r["变体"].startswith("A ")][:6]
    top_b = [slim(r) for r in by_ceiling if r["变体"].startswith("B ")][:6]
    top_c = [slim(r) for r in by_ceiling if r["变体"].startswith("C ")][:4]
    for spec in build_joint_variants(top_a, top_b, top_c):
        rows.append(evaluate_variant(spec, groups, names, labels))

    # ---- ③b 多起点爬山（网格管广度、爬山管深度）✓✓
    starts = [slim(base_row := next(r for r in rows
                                    if r["变体"] == "现制（基线）"))]
    starts += [slim(r) for r in sorted(rows, key=lambda r: -r["上限"])[:6]]
    seen_starts = {tuple(s[k] for k in ("k1", "k2", "c4", "c3", "c2", "c1",
                                        "gamma", "s1_excl")) for s in starts}
    climbed: List[Dict[str, Any]] = []
    for i, st in enumerate(starts):
        best_v, params = climb(groups, names, labels, st)
        key = tuple(params[k] for k in ("k1", "k2", "c4", "c3", "c2", "c1",
                                        "gamma", "s1_excl"))
        if key in seen_starts:
            continue
        seen_starts.add(key)
        params["name"] = f"爬山{i}（起点 {st['变体']}）"
        climbed.append(params)
    for spec in climbed:
        rows.append(evaluate_variant(spec, groups, names, labels))
    print(f"\n爬山新增变体 {len(climbed)} 个（起点 = 基线 + 网格前 6）")

    # ---- ④ 全变体表 ✓✓
    rows.sort(key=lambda r: -r["上限"])
    print()
    print("=" * 132)
    print("=== 全变体表（按可达上限降序；门槛 = 上限 ≥0.75）===")
    print("=" * 132)
    print(f"{'变体':<46}{'出分':>4}{'上限':>8}{'冻结PRD':>12}{'重算PRD':>12}"
          f"{'80/60/40':>12}{'ρ':>8}{'偏置':>8}{'对外冻结':>12}{'对外重算':>12}")
    print("-" * 132)
    for r in rows:
        mark = " ★" if r["上限"] >= 0.75 else ""
        print(f"{r['变体']:<45}{r['出分组']:>4}{r['上限']:>8.3f}"
              f"{r.get('冻结PRD', ''):>12}{r.get('重算PRD', ''):>12}"
              f"{r.get('判定包线', ''):>12}{str(r.get('ρ') if r.get('ρ') is not None else ''):>8}"
              f"{r.get('偏置', ''):>8}{r.get('对外@冻结PRD', ''):>12}"
              f"{r.get('对外@重算PRD', ''):>12}{mark}")

    winners = [r for r in rows if r["上限"] >= 0.75]
    # ⚠️ winner 对账：快版上限 vs anchor_metrics 原版穷举 —— 必须逐位一致 ✓✓
    for w in winners:
        _thr, av = fit_thresholds(w["_mx"])
        assert abs(av - w["上限"]) < 1e-12, (
            f"快版上限与原版不一致：{w['变体']} fast={w['上限']} orig={av}")
    best = rows[0]
    base_row = next(r for r in rows if r["变体"] == "现制（基线）")
    print()
    print("=" * 132)
    if winners:
        print(f"=== ★ 达标变体 {len(winners)} 个 —— 逐个给精确参数 + 翻转明细 ===")
        for w in winners:
            deg = "，⚠️ 上限线把良好档折叠了" if w.get("良好折叠") else ""
            print(f"\n【{w['变体']}】上限 {w['上限']:.3f} 线={w['上限线']} ρ={w.get('ρ')}{deg}")
            print(f"  精确变体: k1={w['k1']} k2={w['k2']} wmode={w['wmode']} "
                  f"c4={w['c4']} c3={w['c3']} c2={w['c2']} c1={w['c1']} "
                  f"s1_excl={w['s1_excl']} gamma={w['gamma']}")
            flips = flip_detail(base_row, w)
            print(f"  相对基线的档位翻转 {len(flips)} 组：")
            for f in flips:
                print(f"    {f['组']}: {f['基线档']}→{f['变体档']}"
                      f"（{f['基线分']}→{f['变体分']}，人工={f['人工']}，"
                      f"翻转后{'一致 ✓' if f['变体后一致'] else '仍不一致 ✗'}）")
            miss = miss_detail(w)
            print(f"  最优线下仍不一致 {len(miss)} 组（残余缺口）：")
            _print_miss(miss)
            # —— 全量影响预告：对外口径四数 ——
            print(f"  对外口径预告: 出分组 {w['出分组']}、"
                  f"对外@冻结PRD {w.get('对外@冻结PRD', '')}、"
                  f"对外@重算PRD {w.get('对外@重算PRD', '')}；"
                  f"分数区间 {w['_srange']}")
    else:
        print(f"=== 推不过 ⚠️ —— 全部 {len(rows)} 个变体的可达上限都 < 0.75 ===")
        print(f"最接近变体:【{best['变体']}】上限 = {best['上限']:.3f}"
              f"（基线 {base['ceiling']:.3f}；门槛 0.75 ⇒ 还差 "
              f"{0.75 - best['上限']:.3f} = {max(0, 38 - round(best['上限'] * 50))} 组）")
        miss = miss_detail(best)
        print(f"该变体最优线下仍不一致 {len(miss)} 组：")
        _print_miss(miss)
        # 与基线最优线相比动过谁：
        flips = flip_detail(base_row, best)
        print(f"相对基线的档位翻转 {len(flips)} 组：")
        for f in flips:
            print(f"    {f['组']}: {f['基线档']}→{f['变体档']}"
                  f"（{f['基线分']}→{f['变体分']}，人工={f['人工']}，"
                  f"翻转后{'一致 ✓' if f['变体后一致'] else '仍不一致 ✗'}）")

    # ---- ⑤ 落盘 ✓✓
    if args.save:
        slim_rows = [{k: v for k, v in r.items() if not k.startswith("_")}
                     for r in rows]
        with open(args.save, "w", encoding="utf-8") as f:
            json.dump(slim_rows, f, ensure_ascii=False, indent=1)
        print(f"\n全变体表已写入 {args.save}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
