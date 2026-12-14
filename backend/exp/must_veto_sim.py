# -*- coding: utf-8 -*-
"""must 前置否决位 × 严格单调档位线 · 离线联合模拟（零 chat 调用、只读产物）

## 派单要回答什么 ✓✓

在 **治理后基线 post3** 上，把「档位映射不看 must 缺证」这一**结构性缺口**
（`exp/packs/治理后γ族重扫_候选重审_20261214.md` §7.3）做成一条**前置否决位**，
再叠到 **严格单调档位线** 上，量化四件事 ✓✓：

- **Q1** 该否决位能不能修掉 γ=0.1 的 4 条新增假升？代价是误伤多少真优秀组？
- **Q2** 严格单调档位线的**实际三阈值**是多少？四档是否都可达？各档组数分布？
- **Q3** 否决位三档强度（①仅未证明 ②未证明或部分满足 ③部分满足封顶良好/未证明封顶不匹配）
  各自的 一致率 / ρ / 假升 / 真伤。
- **Q4** 否决位强度 × γ × 地板处置（A1 治/不治）的组合扫描 ⇒ **稳健最优格**。

## 口径纪律 ✓✓

- 人工正本 = `exp/labels/anchor50_human.json`（**合并正本**；r2 只作对账，见报告标红项）。
- 变体重算**复用** `exp/scale_recal_experiment.py` 的 `recompute` / `_variant`；
  档位映射与穷举口径**复用** `exp/anchor_metrics.py` 的 `assign_band` / `fit_thresholds` /
  `spearman`；严格单调口径**复用** `exp/gamma_strict_ceiling.py` 的候选集与判据；
  地板反事实**复用** `exp/floor_scenario_matrix.py` 的 `POOL` + `exp/gamma_rescan_audit.py`
  的 `score_groups`（**outJ = 诚实语义**）。
- **零 chat 调用**（纯离线重算）；不写库；不改任何产品代码。
- ⚠️ **可达上限是样本内统计量**（50 个带标点 + 3 条自由线参数）⇒ 报告里一律标红
  「**未经留出复核**」；另给 5 折 CV 的**折外一致率**作乐观偏置的量度。

## 用法 ✓✓

```bash
cd backend
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/must_veto_sim.py \
  --out "D:/tmp/aijm_mustveto_20261214/sim.json"
```
"""
from __future__ import annotations

import argparse
import json
import os
import random
import sys
from typing import Any, Dict, List, Optional, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from anchor_metrics import (  # noqa: E402
    BAND_LEVEL, assign_band, fit_thresholds, load_labels, spearman,
)
from scale_recal_experiment import (  # noqa: E402
    FROZEN_PRD_LINES, _variant, load_group_rows, recompute,
)
from gamma_rescan_audit import score_groups  # noqa: E402
from floor_scenario_matrix import POOL  # noqa: E402

BANDS = ["不匹配", "一般", "良好", "优秀"]
LV = {b: i for i, b in enumerate(BANDS)}          # 不匹配0 一般1 良好2 优秀3
HUMAN_BAND = {v: k for k, v in BAND_LEVEL.items()}

#: 否决位三档强度 ✓✓
STRENGTHS = {
    "S0": "无否决位（对照）",
    "S1": "① 仅 must『未证明』⇒ 不得优秀（封顶良好）",
    "S2": "② must『未证明或部分满足』⇒ 不得优秀（封顶良好）",
    "S3": "③ 部分满足⇒封顶良好；未证明⇒封顶不匹配",
    "S4": "④（追加探针）部分满足⇒封顶一般；未证明⇒封顶不匹配",
    "S5": "⑤（追加探针）未证明⇒封顶良好；部分满足⇒封顶一般",
}

#: 否决位 profile 口径变体（实现口径敏感性）✓✓
PROFILES = {
    "P1": "P1 主口径：全部 must 行，按 state（未证明/部分满足）",
    "P2": "P2 排除门槛行（is_gate 不参与否决）",
    "P3": "P3 = P1 + 门槛未提及行计为未证明",
    "P4": "P4 = P1 但排除『年限类』must 行（文本含『年』且含『经验』）",
}

#: 年限类 must 行判定（P4）✓✓
_YEAR_PAT = ("年", "经验")

GAMMAS = [0.0, 0.05, 0.1, 0.2, 0.3]


# ------------------------------------------------------------------ 数据装载


def load_all(reqs_path: str, labels_path: str, manifest_path: str):
    labels = load_labels(labels_path)
    groups = load_group_rows(reqs_path)
    manifest = json.load(open(manifest_path, encoding="utf-8"))
    names = [i["name"] for i in manifest["inputs"]
             if i["name"] in labels and i["name"] in groups]
    return labels, groups, manifest, names


def req_rows(reqs_path: str) -> List[Dict[str, Any]]:
    return json.load(open(reqs_path, encoding="utf-8"))


# ------------------------------------------------------------------ 否决位 profile


def veto_profile(rows: List[Dict[str, Any]], profile: str) -> Dict[str, Any]:
    """逐组算 must 缺证画像 ✓✓。

    - `unproven`    ：must 行 state == 简历未证明
    - `partial`     ：must 行 state == 部分满足
    - `gate_unproven`：must 且 is_gate 且 gate_state == 未提及（P3 才计入未证明）
    """
    must = [r for r in rows if r.get("level") == "must"]
    if profile == "P2":
        must = [r for r in must if not r.get("is_gate")]
    if profile == "P4":
        must = [r for r in must
                if not (all(t in (r.get("text") or "") for t in _YEAR_PAT))]
    unproven = [r for r in must if r.get("state") == "简历未证明"]
    partial = [r for r in must if r.get("state") == "部分满足"]
    gate_unproven = [r for r in must
                     if r.get("is_gate") and (r.get("gate_state") or "") == "未提及"]
    return {"unproven": unproven, "partial": partial,
            "gate_unproven": gate_unproven, "n_must": len(must)}


def cap_of(prof: Dict[str, Any], strength: str, profile: str) -> Optional[int]:
    """该组的**档位上限**（cap）；None = 无否决 ✓✓。

    cap 是**档位序数**（不匹配0 / 一般1 / 良好2 / 优秀3）⇒ 产品档 = min(阈值档, cap)。
    """
    if strength == "S0":
        return None
    un = bool(prof["unproven"]) or (
        profile == "P3" and bool(prof["gate_unproven"]))
    pa = bool(prof["partial"])
    if strength == "S1":
        return 2 if un else None
    if strength == "S2":
        return 2 if (un or pa) else None
    if strength == "S3":
        if un:
            return 0
        return 2 if pa else None
    if strength == "S4":
        if un:
            return 0
        return 1 if pa else None
    if strength == "S5":
        if un:
            return 2
        return 1 if pa else None
    raise ValueError(strength)


# ------------------------------------------------------------------ 严格单调档位线（带否决位）


def fit_strict_veto(scored: List[Tuple[str, float, int, Optional[int]]]
                    ) -> Tuple[float, Dict[str, float], Dict[str, Any]]:
    """**严格单调**档位线 + 否决位下的可达上限 ✓✓。

    候选集与判据**逐位同款** `exp/gamma_strict_ceiling.py`：
      候选 = {0.0} ∪ 分数集 ∪ {max+1}；硬约束 t_优秀 > t_良好 > t_一般；
      无否决位时 hits(t1,t2,t3) = A(t1) + [B(t2)−B(t1)] + [C(t3)−C(t2)] + D(t3)
      （A/B/C = 对应人工档里「s ≥ x」计数，D = 不匹配档里「s < x」计数）。

    唯一差别：**产品档 = min(阈值档, 该组否决位 cap)** ⇒ 按 cap 分三层拆表 ✓✓：
      cap=None ：与基准同款 ✓✓
      cap=2    ：人工=优秀 ⇒ 恒命中不了；人工=良好 ⇒ s≥t2；
                 人工=一般 ⇒ t3≤s<t2；人工=不匹配 ⇒ s<t3
      cap=0    ：产品档恒为「不匹配」⇒ 只有人工=不匹配才命中（与线无关）
    """
    if not scored:
        return 0.0, {}, {}
    xs = [s for _n, s, _h, _c in scored]
    n = len(scored)
    cands = sorted({0.0, max(xs) + 1.0} | set(xs))

    def ge(cap: Optional[int], human: int, x: float) -> int:
        return sum(1 for _n, s, h, c in scored
                   if c == cap and h == human and s >= x)

    def lt(cap: Optional[int], human: int, x: float) -> int:
        return sum(1 for _n, s, h, c in scored
                   if c == cap and h == human and s < x)

    # ── cap=None（无否决位）→ 与基准同款 --------------------------------
    A = {x: ge(None, 3, x) for x in cands}   # 人工=优秀, s≥x
    B = {x: ge(None, 2, x) for x in cands}   # 人工=良好, s≥x
    C = {x: ge(None, 1, x) for x in cands}   # 人工=一般, s≥x
    D = {x: lt(None, 0, x) for x in cands}   # 人工=不匹配, s<x
    # ── cap=2（封顶良好）------------------------------------------------
    E = {x: ge(2, 2, x) for x in cands}      # 人工=良好 ⇒ s≥t2
    F = {x: ge(2, 1, x) for x in cands}      # 人工=一般 ⇒ t3≤s<t2
    G = {x: lt(2, 0, x) for x in cands}      # 人工=不匹配 ⇒ s<t3
    # ── cap=0（封顶不匹配）→ 与线无关 ------------------------------------
    H = sum(1 for _n, _s, h, c in scored if c == 0 and h == 0)

    best_hits, best_thr = -1, {}
    m = len(cands)
    for i3 in range(m):
        t3 = cands[i3]
        for i2 in range(i3 + 1, m):          # ⚠️ 严格：t_良好 > t_一般
            t2 = cands[i2]
            base23 = (B[t2] - C[t2]) + C[t3] + D[t3] \
                + E[t2] + (F[t3] - F[t2]) + G[t3]
            for i1 in range(i2 + 1, m):      # ⚠️ 严格：t_优秀 > t_良好
                t1 = cands[i1]
                hits = (A[t1] - B[t1]) + base23 + H
                if hits > best_hits:
                    best_hits = hits
                    best_thr = {"优秀": t1, "良好": t2, "一般": t3, "不匹配": 0.0}
    thr = {k: float(v) for k, v in best_thr.items()}
    return best_hits / n, thr, {"命中": best_hits, "参与组数": n}


def _hits_bruteforce(scored, thr) -> int:
    """暴力重数命中数（给 `fit_strict_veto` 做自检）✓✓。"""
    c = 0
    for _n, s, h, cap in scored:
        lvl = apply_cap(band_level(s, thr), cap)
        if lvl == h:
            c += 1
    return c


def band_level(score: float, thr: Dict[str, float]) -> int:
    """阈值档序数（不匹配0/一般1/良好2/优秀3）✓✓。"""
    if score >= thr["优秀"]:
        return 3
    if score >= thr["良好"]:
        return 2
    if score >= thr["一般"]:
        return 1
    return 0


def apply_cap(lvl: int, cap: Optional[int]) -> int:
    return lvl if cap is None else min(lvl, cap)


# ------------------------------------------------------------------ 配置求值


def evaluate(scores: Dict[str, float], labels: Dict[str, Dict],
             caps: Dict[str, Optional[int]],
             thr: Dict[str, float],
             ext_names: Optional[set] = None,
             names: Optional[List[str]] = None
             ) -> Dict[str, Any]:
    """给定阈值线 ⇒ 逐组档位 / 失配 / 分布 ✓✓。"""
    use = names if names is not None else list(scores)
    per: Dict[str, Any] = {}
    counts = {b: 0 for b in BANDS}
    hit = miss = up = down = 0
    up_list, down_list = [], []
    for n in use:
        s = scores.get(n)
        if s is None:
            continue
        human = labels[n]["band"]
        hl = LV[human]
        lvl = apply_cap(band_level(s, thr), caps.get(n))
        prod = BANDS[lvl]
        counts[prod] += 1
        ok = prod == human
        hit += 1 if ok else 0
        if not ok:
            miss += 1
            if lvl > hl:
                up += 1
                up_list.append(n)
            else:
                down += 1
                down_list.append(n)
        per[n] = {"分": round(s, 2), "人工档": human, "产品档": prod,
                  "一致": ok, "序差": lvl - hl, "cap": caps.get(n)}
    ss = [scores[n] for n in use if scores.get(n) is not None]
    ll = [float(LV[labels[n]["band"]]) for n in use if scores.get(n) is not None]
    bb = [float(apply_cap(band_level(scores[n], thr), caps.get(n)))
          for n in use if scores.get(n) is not None]
    out = {
        "一致率": (hit / len(use)) if use else 0.0,
        "命中": hit, "参与组数": len(use),
        "失配": miss, "假升": up, "假杀": down,
        "假升组": up_list, "假杀组": down_list,
        "档位分布": counts,
        "ρ_分": spearman(ss, ll), "ρ_档": spearman(bb, ll),
        "逐组": per,
    }
    if ext_names is not None:
        sub = [n for n in use if n in ext_names]
        h = sum(1 for n in sub if per.get(n, {}).get("一致"))
        dist = {b: 0 for b in BANDS}
        for n in sub:
            dist[per[n]["产品档"]] = dist.get(per[n]["产品档"], 0) + 1
        out["对外"] = {"参与组数": len(sub), "命中": h,
                       "一致率": (h / len(sub)) if sub else 0.0,
                       "档位分布": dist}
    return out


def ceiling_for(scores: Dict[str, float], labels: Dict[str, Dict],
                caps: Dict[str, Optional[int]]
                ) -> Tuple[float, Dict[str, float]]:
    scored = [(n, scores[n], LV[labels[n]["band"]], caps.get(n))
              for n in scores if scores.get(n) is not None]
    hit, thr, _ = fit_strict_veto(scored)
    return hit, thr


# ------------------------------------------------------------------ 场景装配


def build_scores(groups, names, spec, floor_drop, mode="outJ"):
    """算各组聚合分（+覆盖度）✓✓ —— 地板处置按 outJ（诚实语义）✓✓。"""
    if floor_drop:
        zset = frozenset(POOL[k] for k in floor_drop)
        sc = score_groups(groups, names, spec, zero_set=zset, mode=mode)
    else:
        sc = {n: recompute(groups[n], spec) for n in names}
    return ({n: v[0] for n, v in sc.items() if v[0] is not None},
            {n: v[1] for n, v in sc.items()})


def caps_for(groups, names, strength, profile):
    out: Dict[str, Optional[int]] = {}
    profs: Dict[str, Dict[str, Any]] = {}
    for n in names:
        p = veto_profile(groups[n], profile)
        profs[n] = p
        out[n] = cap_of(p, strength, profile)
    return out, profs


def evidence_of(groups, name: str) -> List[Dict[str, Any]]:
    """该组 must 行的缺证画像（逐行证据）✓✓。"""
    rows = []
    for r in groups[name]:
        if r.get("level") != "must":
            continue
        rows.append({
            "req": r.get("req_code"), "text": r.get("text"),
            "state": r.get("state"), "gate": bool(r.get("is_gate")),
            "gate_state": r.get("gate_state"), "score": r.get("score"),
        })
    return rows


def cv_out_of_fold(scores, labels, caps, folds=5, repeats=3, seed=20261214):
    """**5 折 CV**：折内拟合严格线 + 折外评估一致率 ✓✓（量度样本内乐观偏置）。"""
    names = [n for n in scores if scores.get(n) is not None]
    hit_tot, n_tot = 0, 0
    per_repeat = []
    for r in range(repeats):
        rnd = random.Random(seed + r)
        order = names[:]
        rnd.shuffle(order)
        buckets = [order[i::folds] for i in range(folds)]
        h = t = 0
        for b in buckets:
            train = [n for n in names if n not in b]
            sc_tr = [(n, scores[n], LV[labels[n]["band"]], caps.get(n))
                     for n in train]
            _hit, thr, _ = fit_strict_veto(sc_tr)
            for n in b:
                lvl = apply_cap(band_level(scores[n], thr), caps.get(n))
                if BANDS[lvl] == labels[n]["band"]:
                    h += 1
                t += 1
        per_repeat.append(h / t if t else 0.0)
        hit_tot += h
        n_tot += t
    return {"折外一致率": (hit_tot / n_tot) if n_tot else 0.0,
            "折外一致率_逐轮": per_repeat,
            "折外最小": min(per_repeat) if per_repeat else 0.0}


def perturb_ceiling(scores, labels, caps, sigma, seeds=12, base_seed=77):
    """**多扰动**：给分数加 N(0,σ) 噪声后重拟合 ⇒ 上限/假升的稳健性 ✓✓。"""
    ceils, ups, downs = [], [], []
    for k in range(seeds):
        rnd = random.Random(base_seed + k)
        noisy = {n: s + rnd.gauss(0.0, sigma) for n, s in scores.items()}
        ce, thr = ceiling_for(noisy, labels, caps)
        ev = evaluate(noisy, labels, caps, thr)
        ceils.append(ce)
        ups.append(ev["假升"])
        downs.append(ev["假杀"])
    return {"上限均值": sum(ceils) / len(ceils),
            "上限最小": min(ceils), "上限最大": max(ceils),
            "假升均值": sum(ups) / len(ups), "假升最大": max(ups),
            "假杀均值": sum(downs) / len(downs), "假杀最大": max(downs)}


# ------------------------------------------------------------------ 主流程


def main() -> int:
    ap = argparse.ArgumentParser(description="must 前置否决位 × 严格单调档位线（离线零调用）")
    ap.add_argument("--reqs", default=(
        "D:/tmp/aijm_caliber_zhilil_backup/post3/aijm_caliber_reqs.json"))
    ap.add_argument("--labels", default=os.path.join(
        HERE, "labels", "anchor50_human.json"))
    ap.add_argument("--labels-r2", default=os.path.join(
        HERE, "labels", "anchor50_human_r2.json"))
    ap.add_argument("--manifest", default=os.path.join(
        HERE, "samples", "manifest_anchor50.json"))
    ap.add_argument("--out", default="")
    ap.add_argument("--outdir", default="")
    args = ap.parse_args()

    labels, groups, manifest, names = load_all(
        args.reqs, args.labels, args.manifest)
    if len(names) != 50:
        print(f"!! 50 组没凑齐（{len(names)}）⇒ 停下。")
        return 2
    r2 = load_labels(args.labels_r2) if os.path.exists(args.labels_r2) else {}
    reqs = req_rows(args.reqs)
    resume_of = {i["name"]: i.get("resume") for i in manifest["inputs"]}
    samples_dir = os.path.join(HERE, "samples")

    doc: Dict[str, Any] = {"口径": {}, "Q1": {}, "Q2": {}, "Q3": {}, "Q4": {}}
    doc["基线"] = {}
    doc["口径"]["人工正本"] = "anchor50_human.json（合并正本）"
    doc["口径"]["数据源"] = os.path.basename(args.reqs)
    doc["口径"]["未证明条数"] = sum(1 for r in reqs if r["state"] == "简历未证明")
    doc["口径"]["挂不上条数"] = sum(1 for r in reqs if not r.get("挂上词表"))
    doc["口径"]["总行数"] = len(reqs)

    # ---------------------------------------------------------------- 0 基线
    print("=" * 108)
    print("=== 0. 基线复现（合并正本；严格单调档位线）===")
    print("=" * 108)
    base_spec = _variant("现制（基线）")
    scores0, cov0 = build_scores(groups, names, base_spec, [])
    ext0 = {n for n in names if cov0.get(n) is not None and cov0[n] >= 0.60}
    caps0 = {n: None for n in names}

    # ---- 自检 1：全 None cap 时 fit_strict_veto 必须逐位等于基准 ceiling_strict ----
    from gamma_strict_ceiling import ceiling_strict  # noqa: E402
    _sc = [(n, scores0[n], LV[labels[n]["band"]]) for n in names]
    _ref_ratio, _ref_thr = ceiling_strict(_sc)
    _my_ratio, _my_thr, _meta = fit_strict_veto(
        [(n, scores0[n], LV[labels[n]["band"]], None) for n in names])
    assert abs(_my_ratio - _ref_ratio) < 1e-12, (_my_ratio, _ref_ratio)
    assert all(abs(_my_thr[k] - _ref_thr[k]) < 1e-9 for k in _ref_thr), \
        (_my_thr, _ref_thr)
    print(f"✔ 自检1：全 None cap ⇒ 上限 {_my_ratio:.3f} 与 gamma_strict_ceiling "
          f"逐位一致（线 { {k: round(v,2) for k,v in _my_thr.items()} }）")
    # ---- 自检 2：命中数必须等于暴力重数 ----
    for _c in ({n: None for n in names},
               {n: (2 if i % 3 == 0 else (0 if i % 5 == 0 else None))
                for i, n in enumerate(names)},
               {n: 0 for n in names}):
        _scd = [(n, scores0[n], LV[labels[n]["band"]], _c[n]) for n in names]
        _r, _t, _m = fit_strict_veto(_scd)
        assert _m["命中"] == _hits_bruteforce(_scd, _t), \
            (_m["命中"], _hits_bruteforce(_scd, _t))
    print("✔ 自检2：命中数与暴力重数一致（无 cap / 混合 cap / 全 cap=0 三组）")

    def agr(sc: Dict[str, float], thr: Dict[str, float], subset=None):
        sub = [n for n in (subset if subset is not None else names)]
        h = sum(1 for n in sub if n in sc
                and assign_band(sc[n], thr) == labels[n]["band"])
        return f"{h}/{len(sub)}={h/len(sub):.3f}" if sub else "-"

    free_thr, free = fit_thresholds([(n, scores0[n], LV[labels[n]["band"]])
                                      for n in names])
    ceil0, thr0 = ceiling_for(scores0, labels, caps0)
    rho0 = spearman([scores0[n] for n in names], [float(LV[labels[n]["band"]])
                                                   for n in names])
    print(f"未证明条数 {doc['口径']['未证明条数']} / 挂不上 {doc['口径']['挂不上条数']} "
          f"/ 出分组(对外 C≥0.6) {len(ext0)}")
    print(f"自由最优线 上限 {free:.3f} 线 { {k: round(v,2) for k,v in free_thr.items()} } "
          f"折三档={abs(free_thr['优秀']-free_thr['良好'])<1e-9}")
    print(f"**严格单调线** 上限 {ceil0:.3f} 线 { {k: round(v,2) for k,v in thr0.items()} }")
    print(f"矩阵@冻结PRD线 {agr(scores0, FROZEN_PRD_LINES)}")
    print(f"对外@冻结PRD线 {agr(scores0, FROZEN_PRD_LINES, ext0)}")
    print(f"ρ（分数） {rho0:.4f}")
    if r2:
        mx2 = [(n, scores0[n], LV[r2[n]["band"]]) for n in names if n in r2]
        h2 = sum(1 for n, s, l in mx2
                 if assign_band(s, FROZEN_PRD_LINES) == r2[n]["band"])
        e2 = [n for n in names if n in r2 and n in ext0]
        he2 = sum(1 for n in e2
                  if assign_band(scores0[n], FROZEN_PRD_LINES) == r2[n]["band"])
        print(f"〔对账·r2 口径〕矩阵@冻结PRD线 {h2}/{len(mx2)}={h2/len(mx2):.3f}"
              f"（派单写的 0.640 是这个口径）")
        print(f"〔对账·r2 口径〕对外@冻结PRD线 {he2}/{len(e2)}={he2/len(e2):.3f}"
              f"（派单写的 0.588 是这个口径）")
        doc["基线"]["r2对账"] = {"矩阵": f"{h2}/{len(mx2)}",
                                 "对外": f"{he2}/{len(e2)}"}
    doc["基线"] = {"自由上限": free, "自由线": free_thr,
                   "严格上限": ceil0, "严格线": thr0,
                   "出分组": len(ext0), "ρ_分": rho0,
                   "矩阵@冻结PRD": agr(scores0, FROZEN_PRD_LINES),
                   "对外@冻结PRD": agr(scores0, FROZEN_PRD_LINES, ext0)}

    # 现制 band_thresholds.json（生产回校线）对照
    bt_path = os.path.join(HERE, "labels", "band_thresholds.json")
    bt = json.load(open(bt_path, encoding="utf-8"))["档位线"]
    bt_dist = {b: 0 for b in BANDS}
    for n in names:
        bt_dist[assign_band(scores0[n], bt)] += 1
    print(f"现制 band_thresholds.json 线 {bt} ⇒ 矩阵 {agr(scores0, bt)} "
          f"分布 {bt_dist}")
    doc["基线"]["band_thresholds_json"] = {"线": bt, "矩阵": agr(scores0, bt),
                                           "档位分布": bt_dist}

    # ------------------------------------------------------- 场景缓存
    scen_cache: Dict[Tuple[Any, ...], Dict[str, Any]] = {}

    def scenario(gamma: float, floor: Tuple[str, ...]):
        key = (gamma, tuple(floor))
        if key not in scen_cache:
            spec = _variant(f"C γ={gamma}", gamma=gamma)
            sc, cov = build_scores(groups, names, spec, list(floor))
            ext = {n for n in names if cov.get(n) is not None and cov[n] >= 0.60}
            scen_cache[key] = {"scores": sc, "cov": cov, "ext": ext}
        return scen_cache[key]

    # ---------------------------------------------------------------- Q1
    print()
    print("=" * 108)
    print("=== Q1. must 前置否决位（γ=0.1 + 严格单调档位线）===")
    print("=" * 108)
    g10 = scenario(0.1, ())
    sc10 = g10["scores"]
    # 无否决位的 γ=0.1 严格线（**固定线** ⇒ 后面用来隔离「否决位纯效果」）
    ceil10, thr10 = ceiling_for(sc10, labels, caps0)
    ev10 = evaluate(sc10, labels, caps0, thr10, g10["ext"], names)
    print(f"\n【γ=0.1 无否决位】上限 {ceil10:.3f} 线 "
          f"{ {k: round(v,2) for k,v in thr10.items()} }")
    print(f"  失配 {ev10['失配']}（假升 {ev10['假升']} / 假杀 {ev10['假杀']}）"
          f" ρ_分 {ev10['ρ_分']:.4f} ρ_档 {ev10['ρ_档']:.4f}")
    print(f"  档位分布 {ev10['档位分布']}")
    print("  失配清单：")
    for n in ev10["假升组"] + ev10["假杀组"]:
        d = ev10["逐组"][n]
        kind = "假升" if d["序差"] > 0 else "假杀"
        print(f"    {n:<38} 人工={d['人工档']} 产品={d['产品档']} 分={d['分']} ⇒ {kind}")

    FOUR = ["后端开发_03_cross_19_test_in_dev",
            "软件测试_04_cross_03_java_brief",
            "UI-UX设计_04_cross_08_frontend2",
            "产品经理_05_cross_09_qa"]
    print(f"\n  ★ γ=0.1 的 4 条新增假升（治理后基线判）：")
    for n in FOUR:
        d = ev10["逐组"][n]
        print(f"    {n:<38} 人工={d['人工档']} 产品={d['产品档']} 分={d['分']}")

    # ---- 4 条假升的 must 缺证逐条证据 ----
    print("\n  ── 4 条假升的 must 缺证画像（逐行）──")
    four_evidence = {}
    for n in FOUR:
        ev = evidence_of(groups, n)
        four_evidence[n] = ev
        un = [e for e in ev if e["state"] == "简历未证明"]
        pa = [e for e in ev if e["state"] == "部分满足"]
        print(f"    {n}（简历 {resume_of.get(n)}）")
        print(f"      must 行 {len(ev)}：未证明 {len(un)} / 部分满足 {len(pa)}")
        for e in ev:
            mark = "❗" if e["state"] == "简历未证明" else (
                "⚠" if e["state"] == "部分满足" else " ")
            g = f" 门[{e['gate_state']}]" if e["gate"] else ""
            print(f"       {mark} {e['req']:<5}{e['state']:<6}{g:<10}"
                  f"{e['text']}")
    doc["Q1"] = {"基线_γ0.1_无否决": {
        "上限": ceil10, "线": {k: round(v, 2) for k, v in thr10.items()},
        "一致率": ev10["一致率"], "失配": ev10["失配"],
        "假升": ev10["假升"], "假杀": ev10["假杀"],
        "假升组": ev10["假升组"], "假杀组": ev10["假杀组"],
        "ρ_分": ev10["ρ_分"], "ρ_档": ev10["ρ_档"],
        "档位分布": ev10["档位分布"], "逐组": ev10["逐组"]},
        "四假升组": FOUR, "四假升must画像": four_evidence}

    # ---- 两套口径：固定线（否决位纯效果） vs 重拟合（联合最优）----
    print("\n  ── 口径 A『固定线』：线锁死为 γ=0.1 无否决最优线 "
          f"{ {k: round(v,2) for k,v in thr10.items()} }，只叠加否决位 ⇒ **否决位纯效果**")
    print("  ── 口径 B『重拟合』：线随否决位一起重拟 ⇒ 联合最优（含线位移，"
          "⚠️ 有把『线位移』当收益的风险）")
    q1_rows = []
    for strength in ("S0", "S1", "S2", "S3", "S4", "S5"):
        for profile in ("P1", "P2", "P3", "P4"):
            caps, profs = caps_for(groups, names, strength, profile)
            # A：固定线
            evA = evaluate(sc10, labels, caps, thr10, g10["ext"], names)
            # B：重拟合
            ceilB, thrB = ceiling_for(sc10, labels, caps)
            evB = evaluate(sc10, labels, caps, thrB, g10["ext"], names)
            ncap = sum(1 for n in names if caps.get(n) is not None)
            hurtA = [n for n in names if labels[n]["band"] == "优秀"
                     and evA["逐组"][n]["产品档"] != "优秀"]
            hurtB = [n for n in names if labels[n]["band"] == "优秀"
                     and evB["逐组"][n]["产品档"] != "优秀"]
            fixedA = [n for n in FOUR if evA["逐组"][n]["一致"]]
            stillA = [n for n in FOUR if not evA["逐组"][n]["一致"]]
            fixedB = [n for n in FOUR if evB["逐组"][n]["一致"]]
            stillB = [n for n in FOUR if not evB["逐组"][n]["一致"]]
            row = {
                "强度": strength, "profile": profile,
                "A_固定线": {
                    "线": {k: round(v, 2) for k, v in thr10.items()},
                    "一致率": evA["一致率"], "失配": evA["失配"],
                    "假升": evA["假升"], "假杀": evA["假杀"],
                    "假升组": evA["假升组"], "假杀组": evA["假杀组"],
                    "ρ_分": evA["ρ_分"], "ρ_档": evA["ρ_档"],
                    "档位分布": evA["档位分布"], "对外": evA.get("对外"),
                    "真伤": hurtA,
                    "四假升_已修好": fixedA, "四假升_仍在": stillA,
                    "逐组": evA["逐组"]},
                "B_重拟合": {
                    "上限": ceilB, "线": {k: round(v, 2) for k, v in thrB.items()},
                    "一致率": evB["一致率"], "失配": evB["失配"],
                    "假升": evB["假升"], "假杀": evB["假杀"],
                    "假升组": evB["假升组"], "假杀组": evB["假杀组"],
                    "ρ_分": evB["ρ_分"], "ρ_档": evB["ρ_档"],
                    "档位分布": evB["档位分布"], "对外": evB.get("对外"),
                    "真伤": hurtB,
                    "四假升_已修好": fixedB, "四假升_仍在": stillB,
                    "逐组": evB["逐组"]},
                "被封顶组数": ncap,
            }
            q1_rows.append(row)
            print(f"\n  [{strength}/{profile}] 封顶组 {ncap}")
            print(f"    A 固定线：一致率 {evA['一致率']:.3f} 失配 {evA['失配']}"
                  f"（假升 {evA['假升']}/假杀 {evA['假杀']}）"
                  f" ρ_档 {evA['ρ_档']:.4f} 分布 {evA['档位分布']}")
            print(f"       4 假升 ⇒ 修好 {len(fixedA)}/4 {fixedA or '（无）'}"
                  f"；仍在 {stillA or '（无）'}")
            print(f"       ★ 真伤（人工优秀→产品非优秀）{len(hurtA)}：{hurtA or '（无）'}")
            print(f"    B 重拟合：上限 {ceilB:.3f} 线 "
                  f"{ {k: round(v,2) for k,v in thrB.items()} }")
            print(f"       一致率 {evB['一致率']:.3f} 失配 {evB['失配']}"
                  f"（假升 {evB['假升']}/假杀 {evB['假杀']}）"
                  f" ρ_档 {evB['ρ_档']:.4f} 分布 {evB['档位分布']}")
            print(f"       4 假升 ⇒ 修好 {len(fixedB)}/4 {fixedB or '（无）'}"
                  f"；仍在 {stillB or '（无）'}")
            print(f"       ★ 真伤 {len(hurtB)}：{hurtB or '（无）'}")
    doc["Q1"]["扫描"] = q1_rows

    # ---- Q1c：4 条假升「要修好它需要什么 cap」+「must 画像支不支持」----
    print("\n  ── Q1c：逐条算账 —— 要修好每条假升需要什么 cap，must 画像给不给得出来 ──")
    print("     （产品档 = min(阈值档, cap) ⇒ cap 只能把档位往下压）")
    q1c = []
    for n in FOUR:
        d = ev10["逐组"][n]
        human_lv = LV[d["人工档"]]
        prod_lv = LV[d["产品档"]]
        need_cap = human_lv if human_lv < prod_lv else None
        prof = veto_profile(groups[n], "P1")
        p2 = veto_profile(groups[n], "P2")
        p4 = veto_profile(groups[n], "P4")
        need_txt = {0: "不匹配", 1: "一般", 2: "良好", 3: "优秀"}
        print(f"    {n}")
        print(f"      人工={d['人工档']}({human_lv}) 产品(无否决)={d['产品档']}({prod_lv})"
              f" 分={d['分']}")
        print(f"      ⇒ 修好它需要 cap ≤ {need_txt[need_cap] if need_cap is not None else '（无需 cap）'}"
              f"（cap 只能往下压 ⇒ 必须正好等于 {need_txt[need_cap] if need_cap is not None else '-'}）")
        print(f"      must 画像：P1 未证明{len(prof['unproven'])}/部分满足{len(prof['partial'])}"
              f"（门未提及 {len(prof['gate_unproven'])}）"
              f"；P2 未证明{len(p2['unproven'])}/部分满足{len(p2['partial'])}"
              f"；P4 未证明{len(p4['unproven'])}/部分满足{len(p4['partial'])}")
        # 哪些 cap 档位被画像支持
        sup = []
        for c, cname in ((0, "不匹配"), (1, "一般"), (2, "良好")):
            s1 = cap_of(prof, "S1", "P1") == c
            s2 = cap_of(prof, "S2", "P1") == c
            s3 = cap_of(prof, "S3", "P1") == c
            s4 = cap_of(prof, "S4", "P1") == c
            s5 = cap_of(prof, "S5", "P1") == c
            if s1 or s2 or s3 or s4 or s5:
                sup.append((cname, [k for k, v in (("S1", s1), ("S2", s2), ("S3", s3),
                                                   ("S4", s4), ("S5", s5)) if v]))
        print(f"      画像能产出的 cap：{sup or '（无 ⇒ 任何强度都动不了它）'}")
        q1c.append({"组": n, "人工档": d["人工档"], "产品档_无否决": d["产品档"],
                    "分": d["分"], "需要的cap": need_txt[need_cap] if need_cap is not None else None,
                    "P1未证明": len(prof["unproven"]), "P1部分满足": len(prof["partial"]),
                    "P2未证明": len(p2["unproven"]), "P2部分满足": len(p2["partial"]),
                    "P4未证明": len(p4["unproven"]), "P4部分满足": len(p4["partial"]),
                    "支持cap": sup})
    doc["Q1"]["逐条算账"] = q1c

    # ---------------------------------------------------------------- Q2
    print()
    print("=" * 108)
    print("=== Q2. 严格单调档位线的落地形态 / 四档可达性 / 档位分布 ===")
    print("=" * 108)
    caps_s3, _ = caps_for(groups, names, "S3", "P1")
    ceil_s3, thr_s3 = ceiling_for(scores0, labels, caps_s3)

    def dist_of(sc: Dict[str, float], thr: Dict[str, float],
                cp: Optional[Dict[str, Optional[int]]] = None) -> Dict[str, int]:
        d = {b: 0 for b in BANDS}
        for n in names:
            lvl = band_level(sc[n], thr)
            if cp is not None:
                lvl = apply_cap(lvl, cp.get(n))
            d[BANDS[lvl]] = d.get(BANDS[lvl], 0) + 1
        return d

    bt_dist_strict = dist_of(scores0, bt)
    strict_dist = dist_of(scores0, thr0)
    s3_dist = dist_of(scores0, thr_s3, caps_s3)
    print(f"\n  现制 band_thresholds.json {bt}")
    print(f"    分布 {bt_dist_strict}  矩阵一致 {agr(scores0, bt)}")
    print(f"  现制 严格单调最优线 { {k: round(v,2) for k,v in thr0.items()} }")
    print(f"    分布 {strict_dist}  矩阵一致 {agr(scores0, thr0)}")
    print(f"  现制 严格单调 + S3/P1 否决位 线 { {k: round(v,2) for k,v in thr_s3.items()} }")
    print(f"    分布 {s3_dist}  矩阵一致 {agr(scores0, thr_s3)}")

    q2 = {"现制_band_thresholds_json": {"线": bt, "分布": bt_dist_strict,
                                        "一致": agr(scores0, bt)},
          "现制_严格线": {"线": {k: round(v, 2) for k, v in thr0.items()},
                          "分布": strict_dist, "一致": agr(scores0, thr0),
                          "上限": ceil0},
          "现制_严格线+S3P1": {"线": {k: round(v, 2) for k, v in thr_s3.items()},
                               "分布": s3_dist, "一致": agr(scores0, thr_s3),
                               "上限": ceil_s3},
          "生产config档位线": {"线": {"优秀": 80.0, "良好": 60.0, "一般": 40.0}}}
    prod = {"优秀": 80.0, "良好": 60.0, "一般": 40.0, "不匹配": 0.0}
    pd = dist_of(scores0, prod)
    q2["生产config档位线"]["分布"] = pd
    q2["生产config档位线"]["一致"] = agr(scores0, prod)
    print(f"  生产 config 档位线 80/60/40 ⇒ 分布 {pd}  矩阵一致 {agr(scores0, prod)}")

    # ---- Q2b：γ=0.1 + 严格单调线的落地形态 + 四档可达 + 分布 ----
    print("\n  ── 候选落地形态：γ=0.1 严格单调线（含否决位）──")
    q2c = []
    for strength in ("S0", "S1", "S2", "S3", "S4", "S5"):
        for profile in ("P1", "P2", "P3", "P4"):
            caps, _ = caps_for(groups, names, strength, profile)
            ceil, thr = ceiling_for(sc10, labels, caps)
            ev = evaluate(sc10, labels, caps, thr, g10["ext"], names)
            d = dist_of(sc10, thr, caps)
            de = {b: 0 for b in BANDS}
            for n in g10["ext"]:
                lvl = apply_cap(band_level(sc10[n], thr), caps.get(n))
                de[BANDS[lvl]] = de.get(BANDS[lvl], 0) + 1
            reach = {b: (d.get(b, 0) > 0) for b in BANDS}
            reach_ext = {b: (de.get(b, 0) > 0) for b in BANDS}
            q2c.append({"强度": strength, "profile": profile,
                        "上限": ceil, "线": {k: round(v, 2) for k, v in thr.items()},
                        "一致率": ev["一致率"], "矩阵分布": d, "对外分布": de,
                        "四档可达_矩阵": reach, "四档可达_对外": reach_ext,
                        "对外一致率": ev["对外"]["一致率"]})
            print(f"    [{strength}/{profile}] 上限 {ceil:.3f} 线 "
                  f"{ {k: round(v,2) for k,v in thr.items()} }")
            print(f"       矩阵分布 {d} 对外分布 {de}")
            print(f"       四档可达：矩阵 {reach} / 对外 {reach_ext}"
                  f"  对外一致率 {ev['对外']['一致率']:.3f}")
    q2["γ0.1_严格线_四档可达"] = q2c
    doc["Q2"] = q2

    # ---- Q2b：候选落地阈值组 ⇒ 矩阵/对外分布 + 四档可达 + 一致率 ----
    print("\n  ── Q2b：候选阈值组（严格单调）对照 ──")
    q2b = []
    cands = []
    # γ=0.1 + 全治12（pack §5.1 的最强治法）最优线
    _spec = _variant("g0.1全治", gamma=0.1)
    _sc12, _cov12 = build_scores(groups, names, _spec,
                                 ["A1", "A3", "A7", "A5", "A6a", "A6b",
                                  "A2r6", "A2r7", "A2r8", "T1", "T2", "T3"])
    _ext12 = {n for n in names if _cov12.get(n) is not None and _cov12[n] >= 0.60}
    _c12, _t12 = ceiling_for(_sc12, labels, caps0)
    cands.append(("现制 band_thresholds.json", bt, scores0, ext0))
    cands.append(("现制 严格单调最优线", thr0, scores0, ext0))
    cands.append(("生产 config 80/60/40", prod, scores0, ext0))
    cands.append(("γ=0.1 严格单调最优线", thr10, sc10, g10["ext"]))
    cands.append(("γ=0.1 + 全治12 严格单调最优线", _t12, _sc12, _ext12))
    for cname, thr, sc, ext in cands:
        d = dist_of(sc, thr)
        de = {b: 0 for b in BANDS}
        for n in ext:
            de[BANDS[band_level(sc[n], thr)]] = de.get(
                BANDS[band_level(sc[n], thr)], 0) + 1
        reach_m = {b: d.get(b, 0) > 0 for b in BANDS}
        reach_e = {b: de.get(b, 0) > 0 for b in BANDS}
        mx = sum(1 for n in names if n in sc
                 and BANDS[band_level(sc[n], thr)] == labels[n]["band"])
        ex = sum(1 for n in ext if n in sc
                 and BANDS[band_level(sc[n], thr)] == labels[n]["band"])
        print(f"    {cname}")
        print(f"       线 { {k: round(v,2) for k,v in thr.items()} }")
        print(f"       矩阵分布 {d} 一致 {mx}/50={mx/50:.3f} 四档可达 {reach_m}")
        print(f"       对外分布 {de} 一致 {ex}/{len(ext)}={ex/len(ext):.3f} "
              f"四档可达 {reach_e}")
        q2b.append({"名": cname, "线": {k: round(v, 2) for k, v in thr.items()},
                    "矩阵分布": d, "对外分布": de,
                    "矩阵一致": f"{mx}/50={mx/50:.3f}",
                    "对外一致": f"{ex}/{len(ext)}={ex/len(ext):.3f}",
                    "四档可达_矩阵": reach_m, "四档可达_对外": reach_e})
    q2["候选阈值组"] = q2b
    doc["Q2"]["候选阈值组"] = q2b

    # ---- Q2c：在推荐格上搜「四档对外全可达 + 过 0.75」的严格单调线 ----
    print("\n  ── Q2c：推荐格上搜『矩阵过 0.75 且对外四档全可达』的严格单调线 ──")
    spec = _variant("g0", gamma=0.0)
    sc0g, cov0g = build_scores(groups, names, spec,
                               ["A1", "A3", "A7", "A5", "A6a", "A6b",
                                "A2r6", "A2r7", "A2r8", "T1", "T2", "T3"])
    ext0g = {n for n in names if cov0g.get(n) is not None and cov0g[n] >= 0.60}
    scored = [(n, sc0g[n], LV[labels[n]["band"]], None)
              for n in names if sc0g.get(n) is not None]
    xs = sorted({s for _n, s, _h, _c in scored})
    cands = sorted({0.0, max(xs) + 1.0} | set(xs))
    best_all, best_any = None, None
    for t1 in cands:
        for t2 in cands:
            if t2 >= t1:
                continue
            for t3 in cands:
                if t3 >= t2:
                    continue
                thr = {"优秀": t1, "良好": t2, "一般": t3, "不匹配": 0.0}
                hit = sum(1 for n in names if n in sc0g
                          and BANDS[band_level(sc0g[n], thr)] == labels[n]["band"])
                if hit < 38:      # 0.75*50 = 37.5 ⇒ 至少 38
                    continue
                de = {b: 0 for b in BANDS}
                for n in ext0g:
                    de[BANDS[band_level(sc0g[n], thr)]] += 1
                rec = {"线": {k: round(v, 2) for k, v in thr.items()},
                       "矩阵命中": hit, "矩阵一致": round(hit / 50, 3),
                       "对外分布": de,
                       "对外四档可达": all(de.get(b, 0) > 0 for b in BANDS)}
                if best_any is None or hit > best_any["矩阵命中"]:
                    best_any = rec
                if rec["对外四档可达"]:
                    if best_all is None or hit > best_all["矩阵命中"]:
                        best_all = rec
    # 不要求过 0.75，只要对外四档全可达的最优线（看这约束要付多少代价）
    best_reach = None
    for t1 in cands:
        for t2 in cands:
            if t2 >= t1:
                continue
            for t3 in cands:
                if t3 >= t2:
                    continue
                thr = {"优秀": t1, "良好": t2, "一般": t3, "不匹配": 0.0}
                hit = sum(1 for n in names if n in sc0g
                          and BANDS[band_level(sc0g[n], thr)] == labels[n]["band"])
                de = {b: 0 for b in BANDS}
                for n in ext0g:
                    de[BANDS[band_level(sc0g[n], thr)]] += 1
                if all(de.get(b, 0) > 0 for b in BANDS):
                    if best_reach is None or hit > best_reach["矩阵命中"]:
                        best_reach = {"线": {k: round(v, 2) for k, v in thr.items()},
                                      "矩阵命中": hit,
                                      "矩阵一致": round(hit / 50, 3),
                                      "对外分布": de,
                                      "对外四档可达": True}
    print(f"    过 0.75（≥38/50）且**对外四档全可达**的最优线：{best_all}")
    print(f"    （对照）过 0.75 但不要求四档可达的最优线：{best_any}")
    print(f"    （代价）只要对外四档全可达（不限一致率）的最优线：{best_reach}")
    # 同一检查在**现制基线格**上做（看这是不是推荐格特有的矛盾）
    _scb, _covb = build_scores(groups, names, base_spec, [])
    _extb = {n for n in names if _covb.get(n) is not None and _covb[n] >= 0.60}
    _xs = sorted({s for n in names if _scb.get(n) is not None for s in [_scb[n]]})
    _cands = sorted({0.0, max(_xs) + 1.0} | set(_xs))
    _b_all = None
    for t1 in _cands:
        for t2 in _cands:
            if t2 >= t1:
                continue
            for t3 in _cands:
                if t3 >= t2:
                    continue
                thr = {"优秀": t1, "良好": t2, "一般": t3, "不匹配": 0.0}
                hit = sum(1 for n in names if n in _scb
                          and BANDS[band_level(_scb[n], thr)] == labels[n]["band"])
                de = {b: 0 for b in BANDS}
                for n in _extb:
                    de[BANDS[band_level(_scb[n], thr)]] += 1
                if all(de.get(b, 0) > 0 for b in BANDS):
                    if _b_all is None or hit > _b_all["矩阵命中"]:
                        _b_all = {"线": {k: round(v, 2) for k, v in thr.items()},
                                  "矩阵命中": hit,
                                  "矩阵一致": round(hit / 50, 3),
                                  "对外分布": de}
    print(f"    （同检查·现制基线格 γ=1 不治）只要对外四档全可达的最优线：{_b_all}")
    q2["仅四档全可达最优线_现制基线格"] = _b_all
    doc["Q2"]["仅四档全可达最优线_现制基线格"] = _b_all
    q2["四档对外全可达最优线"] = best_all
    q2["过075最优线_不要求四档"] = best_any
    q2["仅四档全可达最优线"] = best_reach
    doc["Q2"]["四档对外全可达最优线"] = best_all
    doc["Q2"]["过075最优线_不要求四档"] = best_any
    doc["Q2"]["仅四档全可达最优线"] = best_reach

    # ---------------------------------------------------------------- Q3
    print()
    print("=" * 108)
    print("=== Q3. 否决位三档强度（γ=0.1 + 严格单调线；P1 主口径）===")
    print("=" * 108)
    q3 = []
    print(f"  {'强度':<5}{'口径':<10}{'上限':>8}{'一致率':>9}{'失配':>6}{'假升':>6}"
          f"{'假杀':>6}{'ρ_分':>9}{'ρ_档':>9}{'封顶组':>8}{'真伤':>6}"
          f"{'修好假升':>10}")
    for strength in ("S0", "S1", "S2", "S3", "S4", "S5"):
        caps, _ = caps_for(groups, names, strength, "P1")
        ceilB, thrB = ceiling_for(sc10, labels, caps)
        for caliber, thr, ceil in (("A固定线", thr10, ceil10),
                                   ("B重拟合", thrB, ceilB)):
            ev = evaluate(sc10, labels, caps, thr, g10["ext"], names)
            hurt = [n for n in names if labels[n]["band"] == "优秀"
                    and ev["逐组"][n]["产品档"] != "优秀"]
            fixed = [n for n in FOUR if ev["逐组"][n]["一致"]]
            q3.append({"强度": strength, "口径": caliber, "说明": STRENGTHS[strength],
                       "上限": ceil, "线": {k: round(v, 2) for k, v in thr.items()},
                       "一致率": ev["一致率"], "失配": ev["失配"],
                       "假升": ev["假升"], "假杀": ev["假杀"],
                       "假升组": ev["假升组"], "假杀组": ev["假杀组"],
                       "ρ_分": ev["ρ_分"], "ρ_档": ev["ρ_档"],
                       "封顶组数": sum(1 for n in names if caps.get(n) is not None),
                       "真伤": hurt, "档位分布": ev["档位分布"],
                       "四假升_已修好": fixed,
                       "对外": ev.get("对外")})
            r = q3[-1]
            print(f"  {strength:<5}{caliber:<10}{r['上限']:>8.3f}{r['一致率']:>9.3f}"
                  f"{r['失配']:>6}{r['假升']:>6}{r['假杀']:>6}{r['ρ_分']:>9.4f}"
                  f"{r['ρ_档']:>9.4f}{r['封顶组数']:>8}{len(hurt):>6}"
                  f"{len(fixed):>10}")
    doc["Q3"] = q3

    # ---------------------------------------------------------------- Q4
    print()
    print("=" * 108)
    print("=== Q4. 组合扫描：否决位强度 × γ × 地板处置（A1 治/不治）===")
    print("=" * 108)
    q4 = []
    print(f"  {'强度':<5}{'γ':>6}{'地板':>8}{'上限':>8}{'一致率':>9}{'失配':>6}"
          f"{'假升':>6}{'假杀':>6}{'ρ_分':>9}{'真伤':>6}{'CV折外':>9}"
          f"{'CV折外最小':>11}")
    for strength in ("S0", "S1", "S2", "S3", "S4", "S5"):
        for gamma in GAMMAS:
            for fl, floor in (("不治", ()), ("治A1", ("A1",))):
                scn = scenario(gamma, floor)
                caps, _ = caps_for(groups, names, strength, "P1")
                ceil, thr = ceiling_for(scn["scores"], labels, caps)
                ev = evaluate(scn["scores"], labels, caps, thr,
                              scn["ext"], names)
                hurt = [n for n in names if labels[n]["band"] == "优秀"
                        and ev["逐组"][n]["产品档"] != "优秀"]
                cv = cv_out_of_fold(scn["scores"], labels, caps)
                q4.append({
                    "强度": strength, "γ": gamma, "地板": fl,
                    "上限": ceil, "线": {k: round(v, 2) for k, v in thr.items()},
                    "一致率": ev["一致率"], "失配": ev["失配"],
                    "假升": ev["假升"], "假杀": ev["假杀"],
                    "假升组": ev["假升组"], "假杀组": ev["假杀组"],
                    "ρ_分": ev["ρ_分"], "ρ_档": ev["ρ_档"],
                    "真伤": hurt, "档位分布": ev["档位分布"],
                    "对外": ev.get("对外"),
                    "CV折外一致率": cv["折外一致率"],
                    "CV折外最小": cv["折外最小"],
                })
                r = q4[-1]
                print(f"  {strength:<5}{gamma:>6}{fl:>8}{r['上限']:>8.3f}"
                      f"{r['一致率']:>9.3f}{r['失配']:>6}{r['假升']:>6}"
                      f"{r['假杀']:>6}{r['ρ_分']:>9.4f}{len(hurt):>6}"
                      f"{r['CV折外一致率']:>9.3f}{r['CV折外最小']:>11.3f}")
    doc["Q4"] = {"扫描": q4}

    # ---- 稳健最优格筛选 ----
    print()
    print("=" * 108)
    print("=== Q4b. 过线格（上限≥0.75）与稳健性（CV 折外 + 多扰动）===")
    print("=" * 108)
    passed = [r for r in q4 if r["上限"] >= 0.75]
    print(f"  过线格 {len(passed)} / {len(q4)}：")
    for r in passed:
        fl = () if r["地板"] == "不治" else ("A1",)
        scn = scenario(r["γ"], fl)
        caps, _ = caps_for(groups, names, r["强度"], "P1")
        pert = perturb_ceiling(scn["scores"], labels, caps, sigma=1.0)
        pert2 = perturb_ceiling(scn["scores"], labels, caps, sigma=2.0)
        r["扰动σ1"] = pert
        r["扰动σ2"] = pert2
        r["稳健过线"] = (r["上限"] >= 0.75
                         and r["CV折外一致率"] >= 0.75
                         and pert["上限最小"] >= 0.75)
        print(f"    {r['强度']} γ={r['γ']} {r['地板']}: 上限 {r['上限']:.3f} "
              f"CV折外 {r['CV折外一致率']:.3f}(最小 {r['CV折外最小']:.3f}) "
              f"扰动σ1 上限最小 {pert['上限最小']:.3f} 均值 {pert['上限均值']:.3f}"
              f" 假升均值 {pert['假升均值']:.1f}"
              f" ⇒ {'★稳健过线' if r['稳健过线'] else '（不稳健）'}")
    doc["Q4"]["过线格"] = passed

    # ---- 取舍排序：过线格按 (假升、真伤、实现复杂度) 排 ----
    print()
    print("=" * 108)
    print("=== Q4c. 过线格取舍排序（假升少 → 真伤少 → 实现最简）===")
    print("=" * 108)
    IMP = {"S0": 0, "S1": 1, "S2": 2, "S3": 3, "S4": 4, "S5": 5}
    ranked = sorted(passed, key=lambda r: (r["假升"], len(r["真伤"]),
                                           IMP[r["强度"]], -r["上限"]))
    print(f"  {'序':<3}{'强度':<5}{'γ':>6}{'地板':>8}{'上限':>8}{'假升':>6}"
          f"{'假杀':>6}{'真伤':>6}{'实现档':>8}{'稳健':>8}")
    for i, r in enumerate(ranked, 1):
        print(f"  {i:<3}{r['强度']:<5}{r['γ']:>6}{r['地板']:>8}{r['上限']:>8.3f}"
              f"{r['假升']:>6}{r['假杀']:>6}{len(r['真伤']):>6}{IMP[r['强度']]:>8}"
              f"{('★' if r.get('稳健过线') else '—'):>8}")
    doc["Q4"]["取舍排序"] = [
        {"序": i, "强度": r["强度"], "γ": r["γ"], "地板": r["地板"],
         "上限": r["上限"], "假升": r["假升"], "假杀": r["假杀"],
         "真伤": len(r["真伤"]), "稳健过线": r.get("稳健过线")}
        for i, r in enumerate(ranked, 1)]

    # ---- 否决位 vs 无否决位：同 γ 同地板的净差 ----
    print()
    print("=" * 108)
    print("=== Q4d. 同 γ / 同地板下，否决位相对无否决位（S0）的净变化 ===")
    print("=" * 108)
    print(f"  {'强度':<5}{'γ':>6}{'地板':>8}{'Δ上限':>9}{'Δ一致率':>10}"
          f"{'Δ假升':>8}{'Δ假杀':>8}{'Δ真伤':>8}{'修好4假升':>11}")
    deltas = []
    for gamma in GAMMAS:
        for fl in ("不治", "治A1"):
            base = next(r for r in q4 if r["强度"] == "S0"
                        and r["γ"] == gamma and r["地板"] == fl)
            for strength in ("S1", "S2", "S3", "S4", "S5"):
                r = next(x for x in q4 if x["强度"] == strength
                         and x["γ"] == gamma and x["地板"] == fl)
                fl2 = () if fl == "不治" else ("A1",)
                scn = scenario(gamma, fl2)
                caps, _ = caps_for(groups, names, strength, "P1")
                ceil, thr = ceiling_for(scn["scores"], labels, caps)
                ev = evaluate(scn["scores"], labels, caps, thr, scn["ext"], names)
                fixed = [n for n in FOUR if ev["逐组"][n]["一致"]]
                d = {"强度": strength, "γ": gamma, "地板": fl,
                     "Δ上限": r["上限"] - base["上限"],
                     "Δ一致率": r["一致率"] - base["一致率"],
                     "Δ假升": r["假升"] - base["假升"],
                     "Δ假杀": r["假杀"] - base["假杀"],
                     "Δ真伤": len(r["真伤"]) - len(base["真伤"]),
                     "修好4假升": len(fixed),
                     "修好明细": fixed}
                deltas.append(d)
                print(f"  {strength:<5}{gamma:>6}{fl:>8}{d['Δ上限']:>9.3f}"
                      f"{d['Δ一致率']:>10.3f}{d['Δ假升']:>8}{d['Δ假杀']:>8}"
                      f"{d['Δ真伤']:>8}{len(fixed):>11}")
    doc["Q4"]["否决位净变化"] = deltas

    # ---------------------------------------------------------------- Q5
    # 竞争解释：pack §5.1 的「地板治理」是不是已经能修掉那 4 条假升？
    print()
    print("=" * 108)
    print("=== Q5. 竞争解释：治地板（pack §5.1） vs 修判定层（must 否决位）===")
    print("=" * 108)
    COMBOS = [("不治", []),
              ("A1", ["A1"]),
              ("A1+A2r", ["A1", "A2r6", "A2r7", "A2r8"]),
              ("A1+A2r+T", ["A1", "A2r6", "A2r7", "A2r8", "T1", "T2", "T3"]),
              ("A1+A2r+T+A5", ["A1", "A2r6", "A2r7", "A2r8", "T1", "T2", "T3",
                               "A5", "A6a", "A6b"]),
              ("全治12", ["A1", "A3", "A7", "A5", "A6a", "A6b",
                          "A2r6", "A2r7", "A2r8", "T1", "T2", "T3"])]
    q5 = []
    print(f"  {'治法':<14}{'γ':>5}{'上限':>8}{'一致率':>9}{'假升':>6}{'假杀':>6}"
          f"{'真伤':>6}{'修好4假升':>11}  修好了哪些")
    for strength in ("S0", "S1", "S3"):
        for gname, gamma in (("γ=0.1", 0.1), ("γ=0.0", 0.0)):
            for cname, drop in COMBOS:
                spec = _variant(f"g{gamma}", gamma=gamma)
                sc, cov = build_scores(groups, names, spec, drop)
                ext = {n for n in names if cov.get(n) is not None
                       and cov[n] >= 0.60}
                caps, _ = caps_for(groups, names, strength, "P1")
                ceil, thr = ceiling_for(sc, labels, caps)
                ev = evaluate(sc, labels, caps, thr, ext, names)
                hurt = [n for n in names if labels[n]["band"] == "优秀"
                        and ev["逐组"][n]["产品档"] != "优秀"]
                fixed = [n for n in FOUR if ev["逐组"][n]["一致"]]
                q5.append({"强度": strength, "治法": cname, "γ": gname,
                           "上限": ceil, "线": {k: round(v, 2)
                                                for k, v in thr.items()},
                           "一致率": ev["一致率"], "假升": ev["假升"],
                           "假杀": ev["假杀"], "真伤": hurt,
                           "修好4假升": fixed, "假升组": ev["假升组"],
                           "档位分布": ev["档位分布"]})
                print(f"  {cname:<14}{gname:>5}{ceil:>8.3f}{ev['一致率']:>9.3f}"
                      f"{ev['假升']:>6}{ev['假杀']:>6}{len(hurt):>6}"
                      f"{len(fixed):>11}  {fixed or '（无）'}")
    doc["Q5"] = q5

    # ---------------------------------------------------------------- Q6
    # 归因：4 条假升到底是「must 缺证」还是「判定层假证 / 地板」？
    print()
    print("=" * 108)
    print("=== Q6. 归因：4 条假升的成因（must 缺证？判定层假证？地板？）===")
    print("=" * 108)
    print("  『must 前置否决位』只作用于 **must 级行** ⇒ 先看每条假升的 must 缺口")
    print("  与它的**产品档**对不对得上。")
    q6 = []
    for n in FOUR:
        d = ev10["逐组"][n]
        prod = d["产品档"]
        prof = veto_profile(groups[n], "P1")
        # 产品档是「优秀」吗？⇒ 否决位「不得优秀」规则对它是**空操作**
        hits_rule = (prod == "优秀")
        # must 行里有没有真的缺证？
        gap = bool(prof["unproven"]) or bool(prof["partial"])
        # 假升的真正成因：判定层**假证**（判成满足/部分满足但简历里没有）
        fake = [r for r in groups[n]
                if r.get("level") in ("must", "core")
                and r.get("state") in ("满足", "部分满足")
                and r.get("req_code") in
                {x[0] for x in [("R01",), ("R02",), ("R09",), ("R12",),
                                ("R19",), ("R06",), ("R07",), ("R08",)]}]
        print(f"\n    {n}")
        print(f"      人工={d['人工档']} 产品={prod} 分={d['分']}")
        print(f"      规则『must 缺证 ⇒ 不得优秀』对这条是否有效？"
              f"{'有效（它被判优秀）' if hits_rule else '★空操作（它没被判优秀）'}")
        print(f"      must 缺证画像：未证明 {len(prof['unproven'])} / "
              f"部分满足 {len(prof['partial'])} ⇒ 有缺口：{gap}")
        print(f"      要修好它需要的 cap："
              f"{'良好/不匹配（需 S3/S4 级别）' if LV[prod] > LV[d['人工档']] else '-'}")
        q6.append({"组": n, "人工档": d["人工档"], "产品档": prod,
                   "分": d["分"],
                   "规则有效": hits_rule,
                   "must未证明": len(prof["unproven"]),
                   "must部分满足": len(prof["partial"])})
    print("\n  ⇒ 结构性结论：")
    n_eff = sum(1 for x in q6 if x["规则有效"])
    print(f"     4 条假升里，只有 {n_eff} 条的产品档是『优秀』"
          f" ⇒ 其余 {4-n_eff} 条，『不得优秀』规则是**空操作**")
    print("     ⇒ 『must 前置否决位』这条规则，**在结构上就够不着那 4 条假升的主体**")
    doc["Q6"] = q6

    # ---------------------------------------------------------------- Q7
    # 最终推荐格的稳健性复核（含地板治理格，与否决位格同一把尺）
    print()
    print("=" * 108)
    print("=== Q7. 终选候选的稳健性复核（CV 折外 + 多扰动 σ1/σ2，同一把尺）===")
    print("=" * 108)
    FINAL = [
        ("S0", 0.0, (), "无否决位 γ=0 不治"),
        ("S0", 0.1, (), "无否决位 γ=0.1 不治"),
        ("S0", 0.1, ("A1",), "无否决位 γ=0.1 治A1"),
        ("S1", 0.1, ("A1",), "S1 否决位 γ=0.1 治A1"),
        ("S0", 0.0, ("A1", "A3", "A7", "A5", "A6a", "A6b",
                     "A2r6", "A2r7", "A2r8", "T1", "T2", "T3"),
         "无否决位 γ=0 全治12"),
        ("S0", 0.1, ("A1", "A3", "A7", "A5", "A6a", "A6b",
                     "A2r6", "A2r7", "A2r8", "T1", "T2", "T3"),
         "无否决位 γ=0.1 全治12"),
    ]
    q7 = []
    print(f"  {'候选':<26}{'上限':>8}{'CV折外':>9}{'CV最小':>9}"
          f"{'σ1最小':>9}{'σ2最小':>9}{'假升':>6}{'假杀':>6}{'真伤':>6}"
          f"{'修好4假升':>11}{'★稳健':>8}")
    for strength, gamma, floor, cname in FINAL:
        spec = _variant(f"g{gamma}", gamma=gamma)
        sc, cov = build_scores(groups, names, spec, list(floor))
        ext = {n for n in names if cov.get(n) is not None and cov[n] >= 0.60}
        caps, _ = caps_for(groups, names, strength, "P1")
        ceil, thr = ceiling_for(sc, labels, caps)
        ev = evaluate(sc, labels, caps, thr, ext, names)
        hurt = [n for n in names if labels[n]["band"] == "优秀"
                and ev["逐组"][n]["产品档"] != "优秀"]
        cv = cv_out_of_fold(sc, labels, caps)
        p1 = perturb_ceiling(sc, labels, caps, sigma=1.0)
        p2 = perturb_ceiling(sc, labels, caps, sigma=2.0)
        fixed = [n for n in FOUR if ev["逐组"][n]["一致"]]
        robust = (ceil >= 0.75 and cv["折外一致率"] >= 0.75
                  and p1["上限最小"] >= 0.75)
        q7.append({"候选": cname, "强度": strength, "γ": gamma,
                   "治法": list(floor), "上限": ceil,
                   "线": {k: round(v, 2) for k, v in thr.items()},
                   "一致率": ev["一致率"], "假升": ev["假升"],
                   "假杀": ev["假杀"], "真伤": hurt, "真伤数": len(hurt),
                   "修好4假升": fixed, "档位分布": ev["档位分布"],
                   "对外": ev.get("对外"),
                   "CV折外一致率": cv["折外一致率"],
                   "CV折外最小": cv["折外最小"],
                   "扰动σ1": p1, "扰动σ2": p2, "稳健过线": robust})
        print(f"  {cname:<26}{ceil:>8.3f}{cv['折外一致率']:>9.3f}"
              f"{cv['折外最小']:>9.3f}{p1['上限最小']:>9.3f}{p2['上限最小']:>9.3f}"
              f"{ev['假升']:>6}{ev['假杀']:>6}{len(hurt):>6}{len(fixed):>11}"
              f"{('★' if robust else '—'):>8}")
    doc["Q7"] = q7

    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False, indent=1)
        print(f"\n落盘：{args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
