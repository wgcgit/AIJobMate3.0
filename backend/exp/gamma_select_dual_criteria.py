# -*- coding: utf-8 -*-
"""γ 选型双判据表（补充节）✓✓ —— 复用 `must_veto_sim.py` 的机器，不重跑 60 格

## 这张表回答什么 ✓✓

在 **「全治12」地板治理** 固定的前提下，**γ 到底该取 0 / 0.05 / 0.1 / 0.2 / 0.3 / 0.75**。

两条判据（**第二条比第一条更硬**）✓✓：
1. **一致率判据**：矩阵一致率（vs **合并正本**）样本内上限 ≥ 0.75，
   **且** 对外一致率（vs 合并正本）≥ 0.75；
2. **产品硬约束判据**：**对外四档全可达**（不匹配/一般/良好/优秀 各 ≥1 组）
   ⇒ **γ=0 / 0.05 / 0.1 会让对外塌成两档 ⇒ 这条直接出局**。

每格给 ① 矩阵样本内上限 ② **CV 折外**矩阵一致率 ③ 对外一致率（样本内 + 折外）
④ **对外四档分布** ⑤ **σ2 扰动下沿** ⑥ 双判据是否满足。

## 口径纪律 ✓✓

- **一切判决（一致率 / ρ / 上限 / 假升假杀）一律 vs 合并正本 `anchor50_human.json`**；
  **r2 仅作历史参照**，不参与任何判决。
- 全部「上限」= 样本内拟合 ⇒ **未经留出复核**；另给 CV 折外与 σ2 扰动下沿。
- 零 chat 调用；只读；不改产品代码。

## 用法 ✓✓

```bash
cd backend
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/gamma_select_dual_criteria.py \
  --out "D:/tmp/aijm_mustveto_20261214/gamma_select.json"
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

from anchor_metrics import load_labels  # noqa: E402
from scale_recal_experiment import (  # noqa: E402
    FROZEN_PRD_LINES, _variant, load_group_rows,
)
from must_veto_sim import (  # noqa: E402
    BANDS, LV, apply_cap, band_level, build_scores, caps_for, ceiling_for,
    evaluate, fit_strict_veto,
)

#: 全治12 地板治理集合（`floor_scenario_matrix.POOL` 的全部 12 条）✓✓
FULL12 = ["A1", "A3", "A7", "A5", "A6a", "A6b",
          "A2r6", "A2r7", "A2r8", "T1", "T2", "T3"]

GAMMAS = [0.0, 0.05, 0.1, 0.2, 0.3, 0.75]

#: γ=1.0 = **现制**（覆盖度 C 完全不进分数，`S_final = S_raw`）⇒ 归因参照组 ✓✓
GAMMA_REF = 1.0


# ------------------------------------------------------------------ CV（矩阵 + 对外）


def cv_dual(scores, labels, caps, ext, folds=5, repeats=3, seed=20261214):
    """**5 折 CV**（3 轮 × 5 折）⇒ **折外**矩阵一致率 + **折外**对外一致率 ✓✓。

    线在**训练折**上拟合（严格单调），在**留出折**上评估 ✓✓。
    对外口径：留出折里落在对外集（C≥0.60）的组才算对外分子分母 ✓✓。
    """
    names = [n for n in scores if scores.get(n) is not None]
    m_hit = e_hit = m_tot = e_tot = 0
    per_m, per_e = [], []
    for r in range(repeats):
        rnd = random.Random(seed + r)
        order = names[:]
        rnd.shuffle(order)
        buckets = [order[i::folds] for i in range(folds)]
        rm = re_ = rt = re_tot = 0
        for b in buckets:
            train = [n for n in names if n not in b]
            sc_tr = [(n, scores[n], LV[labels[n]["band"]], caps.get(n))
                     for n in train]
            _h, thr, _ = fit_strict_veto(sc_tr)
            for n in b:
                lvl = apply_cap(band_level(scores[n], thr), caps.get(n))
                ok = BANDS[lvl] == labels[n]["band"]
                rm += 1 if ok else 0
                rt += 1
                if n in ext:
                    re_ += 1 if ok else 0
                    re_tot += 1
        per_m.append(rm / rt if rt else 0.0)
        # ⚠️ 分母只算**对外组**（与上面 e_tot 同口径）✓✓
        per_e.append(re_ / re_tot if re_tot else 0.0)
        m_hit += rm
        m_tot += rt
        e_hit += re_
        e_tot += re_tot
    return {
        "折外矩阵": (m_hit / m_tot) if m_tot else 0.0,
        "折外矩阵_逐轮": per_m,
        "折外矩阵_最小": min(per_m) if per_m else 0.0,
        "折外对外": (e_hit / e_tot) if e_tot else 0.0,
        "折外对外_最小": min(per_e) if per_e else 0.0,
        "对外折内样本数": e_tot,
    }


# ------------------------------------------------------------------ 对外上限（对外自拟合）


def ext_self_ceiling(scores, labels, caps, ext):
    """**只在外集 17 组上**拟合严格单调线 ⇒ 对外一致率的样本内上限 ✓✓。

    ⚠️ 这只是**参考**：真实产品是**一条全局线**（对外和矩阵共用）⇒
    线上真实对外一致率要看「矩阵拟合线」那一栏。✓✓
    """
    sub = [n for n in scores if n in ext and scores.get(n) is not None]
    if not sub:
        return 0.0, {}
    hit, thr, _ = fit_strict_veto(
        [(n, scores[n], LV[labels[n]["band"]], caps.get(n)) for n in sub])
    return hit, thr


# ------------------------------------------------------------------ σ2 扰动（矩阵 + 对外）


def perturb_dual(scores, labels, caps, ext, sigma, seeds=12, base_seed=77):
    """σ 扰动 ⇒ 上限下沿 + 对外一致率下沿 + 对外四档可达率 ✓✓。"""
    ceils, econs, reach = [], [], []
    for k in range(seeds):
        rnd = random.Random(base_seed + k)
        noisy = {n: s + rnd.gauss(0.0, sigma) for n, s in scores.items()}
        hit, thr = ceiling_for(noisy, labels, caps)
        ev = evaluate(noisy, labels, caps, thr, ext)
        ceils.append(hit)
        econs.append(ev["对外"]["一致率"])
        d = ev["对外"]["档位分布"]
        reach.append(all(d.get(b, 0) > 0 for b in BANDS))
    return {
        "上限均值": sum(ceils) / len(ceils),
        "上限最小": min(ceils),
        "对外一致率均值": sum(econs) / len(econs),
        "对外一致率最小": min(econs),
        "对外四档全可达率": sum(reach) / len(reach),
    }


# ------------------------------------------------------------------ 冻结PRD线口径


def _agr_at(sc, labels, lines, ext=None) -> str:
    """在**指定线**（默认冻结PRD线）上的一致率 ⇒ 「命中/总数=比率」✓✓。"""
    names = [n for n in sc if n in labels]
    if ext is not None:
        names = [n for n in names if n in ext]
    hit = 0
    for n in names:
        s = sc[n]
        lvl = (3 if s >= lines["优秀"] else
               2 if s >= lines["良好"] else
               1 if s >= lines["一般"] else 0)
        if BANDS[lvl] == labels[n]["band"]:
            hit += 1
    return f"{hit}/{len(names)}={hit/len(names):.3f}" if names else "n/a"


# ------------------------------------------------------------------ 双判据联立可行域搜索


def scan_lines(sc, labels, ext, floor_tag):
    """**穷举所有严格单调线** ⇒ 找「对外四档全可达」的线里最优的那条 ✓✓。

    回答的是产品侧真正要问的问题：
    **能不能挑一条线，同时做到「对外四档都发得出来」且「对外/矩阵一致率都 ≥0.75」？**
    ⇒ 这是「双判据联立可行域」问题，与「上限拟合」是两件事 ✓✓。

    返回：对外四档全可达的线中，按 (对外一致率, 矩阵一致率) 排序的最优线；
          以及整体 (对外一致率, 矩阵一致率) 的帕累托前沿若干点。
    """
    cands = sorted({0.0, max(sc.values()) + 1.0} | set(sc.values()))
    m = len(cands)
    ext_names = [n for n in ext if n in sc]
    all_names = [n for n in sc]
    # 预抽人工档与分数，省循环内查表
    eh = {n: labels[n]["band"] for n in ext_names}
    ah = {n: labels[n]["band"] for n in all_names}
    es = {n: sc[n] for n in ext_names}
    as_ = {n: sc[n] for n in all_names}
    LVX = LV
    best = None          # (对外一致率, 矩阵一致率, thr, dist)
    pareto = []
    for i3 in range(m):
        t3 = cands[i3]
        for i2 in range(i3 + 1, m):
            t2 = cands[i2]
            for i1 in range(i2 + 1, m):
                t1 = cands[i1]
                # 对外四档分布（LV: 不匹配0 一般1 良好2 优秀3）
                d = {0: 0, 1: 0, 2: 0, 3: 0}
                ehit = 0
                for n in ext_names:
                    s = es[n]
                    lvl = 3 if s >= t1 else (2 if s >= t2 else (1 if s >= t3 else 0))
                    d[lvl] += 1
                    if BANDS[lvl] == eh[n]:
                        ehit += 1
                if d[0] == 0 or d[1] == 0 or d[2] == 0 or d[3] == 0:
                    continue                      # 对外四档不全可达 ⇒ 出局
                econs = ehit / len(ext_names) if ext_names else 0.0
                mhit = 0
                for n in all_names:
                    s = as_[n]
                    lvl = 3 if s >= t1 else (2 if s >= t2 else (1 if s >= t3 else 0))
                    if BANDS[lvl] == ah[n]:
                        mhit += 1
                mcons = mhit / len(all_names)
                cand = (econs, mcons, {"优秀": t1, "良好": t2, "一般": t3,
                                       "不匹配": 0.0}, dict(d))
                if best is None or (cand[0], cand[1]) > (best[0], best[1]):
                    best = cand
                pareto.append(cand)
    if best is None:
        return None, []
    # 帕累托前沿：不被别人同时在两项上更优的点
    front = []
    for c in pareto:
        dominated = any((p[0] >= c[0] and p[1] >= c[1] and
                         (p[0] > c[0] or p[1] > c[1])) for p in pareto)
        if not dominated:
            front.append(c)
    front.sort(key=lambda c: (-c[0], -c[1]))
    # 去重（同一 对外/矩阵 组合只留一条）
    seen, ded = set(), []
    for c in front:
        k = (round(c[0], 6), round(c[1], 6))
        if k not in seen:
            seen.add(k)
            ded.append(c)
    return best, ded


def joint_feasible(sc, labels, ext, gamma, floor_tag):
    """**穷举所有严格单调线** ⇒ 找「同时满足双判据」的那条线（若存在）✓✓。

    双判据（派单口径）：
      A. 矩阵一致率 ≥0.75 **且** 对外一致率 ≥0.75
      B. 对外四档全可达（不匹配/一般/良好/优秀 各 ≥1 组）
    ⇒ **判据 B 硬于 A**（产品硬约束：线上必须发得出四档）。
    """
    cands = sorted({0.0, max(sc.values()) + 1.0} | set(sc.values()))
    m = len(cands)
    ext_names = [n for n in ext if n in sc]
    all_names = list(sc)
    eh = {n: labels[n]["band"] for n in ext_names}
    ah = {n: labels[n]["band"] for n in all_names}
    es = {n: sc[n] for n in ext_names}
    as_ = {n: sc[n] for n in all_names}
    hits = []
    for i3 in range(m):
        t3 = cands[i3]
        for i2 in range(i3 + 1, m):
            t2 = cands[i2]
            for i1 in range(i2 + 1, m):
                t1 = cands[i1]
                d = {0: 0, 1: 0, 2: 0, 3: 0}
                eh_hit = 0
                for n in ext_names:
                    s = es[n]
                    lvl = 3 if s >= t1 else (2 if s >= t2 else (1 if s >= t3 else 0))
                    d[lvl] += 1
                    if BANDS[lvl] == eh[n]:
                        eh_hit += 1
                if not (d[0] and d[1] and d[2] and d[3]):
                    continue
                m_hit = 0
                for n in all_names:
                    s = as_[n]
                    lvl = 3 if s >= t1 else (2 if s >= t2 else (1 if s >= t3 else 0))
                    if BANDS[lvl] == ah[n]:
                        m_hit += 1
                econs = eh_hit / len(ext_names) if ext_names else 0.0
                mcons = m_hit / len(all_names)
                if econs >= 0.75 and mcons >= 0.75:
                    hits.append((econs, mcons,
                                 {"优秀": t1, "良好": t2, "一般": t3, "不匹配": 0.0},
                                 dict(d)))
    if not hits:
        return None
    hits.sort(key=lambda x: (-x[0], -x[1]))
    return hits


# ------------------------------------------------------------------ 单格计算


def _one_cell(groups, names, labels, caps0, gamma, floor, tag) -> Dict[str, Any]:
    """算一格（γ × 地板）⇒ 全部六项指标 + 诊断字段 ✓✓。"""
    spec = _variant(f"g{gamma}", gamma=gamma)
    sc, cov = build_scores(groups, names, spec, floor)
    ext = {n for n in names if cov.get(n) is not None and cov[n] >= 0.60}
    ceil, thr = ceiling_for(sc, labels, caps0)
    ev = evaluate(sc, labels, caps0, thr, ext, names)
    cv = cv_dual(sc, labels, caps0, ext)
    ext_ceil, _ = ext_self_ceiling(sc, labels, caps0, ext)
    p2 = perturb_dual(sc, labels, caps0, ext, sigma=2.0)
    de = ev["对外"]["档位分布"]
    reach = all(de.get(b, 0) > 0 for b in BANDS)
    c1 = (ev["一致率"] >= 0.75 and ev["对外"]["一致率"] >= 0.75)
    c2 = reach
    # 冻结PRD线口径（= 派单锚 0.471 / 0.580 那一套的口径）⇒ 便于横向对照 ✓✓
    frz = _agr_at(sc, labels, FROZEN_PRD_LINES, None)
    frz_ext = _agr_at(sc, labels, FROZEN_PRD_LINES, ext)
    row = {
        "γ": gamma,
        "标签": tag,
        "地板": list(floor),
        "对外组数": len(ext),
        "矩阵样本内上限": ceil,
        "矩阵一致率": ev["一致率"],
        "CV折外矩阵": cv["折外矩阵"],
        "CV折外矩阵_最小": cv["折外矩阵_最小"],
        "对外一致率_矩阵线": ev["对外"]["一致率"],
        "对外一致率_样本内上限": ext_ceil,
        "CV折外对外": cv["折外对外"],
        "CV折外对外_最小": cv["折外对外_最小"],
        "矩阵@冻结PRD线": frz,
        "对外@冻结PRD线": frz_ext,
        "对外四档分布": de,
        "对外四档全可达": reach,
        "对外缺失档": [b for b in BANDS if de.get(b, 0) == 0],
        "σ2_上限最小": p2["上限最小"],
        "σ2_对外一致率最小": p2["对外一致率最小"],
        "σ2_对外四档全可达率": p2["对外四档全可达率"],
        "判据①一致率": c1,
        "判据②四档全可达": c2,
        "双判据满足": bool(c1 and c2),
        "线": {k: round(v, 2) for k, v in thr.items()},
        "矩阵档位分布": ev["档位分布"],
    }
    print(f"\n  ── {tag} ──")
    print(f"    矩阵：样本内上限 {ceil:.3f}｜CV 折外 {cv['折外矩阵']:.3f}"
          f"（最小 {cv['折外矩阵_最小']:.3f}）")
    print(f"    对外：矩阵线下一致率 {ev['对外']['一致率']:.3f}"
          f"｜对外自拟合上限 {ext_ceil:.3f}"
          f"｜CV 折外 {cv['折外对外']:.3f}"
          f"（最小 {cv['折外对外_最小']:.3f}）｜对外组数 {len(ext)}")
    print(f"    〔冻结PRD线口径〕矩阵 {frz}｜对外 {frz_ext}")
    print(f"    对外四档分布 {de} ⇒ 全可达 {reach}"
          f"（缺：{row['对外缺失档'] or '无'}）")
    print(f"    σ2 扰动：上限下沿 {p2['上限最小']:.3f}"
          f"｜对外一致率下沿 {p2['对外一致率最小']:.3f}"
          f"｜对外四档全可达率 {p2['对外四档全可达率']:.2f}")
    print(f"    线 {row['线']}｜矩阵分布 {ev['档位分布']}")
    print(f"    ⇒ 判据①一致率 {c1}（矩阵≥0.75 且 对外≥0.75）"
          f"｜判据②四档全可达 {c2}｜**双判据 {row['双判据满足']}**")
    return row


# ------------------------------------------------------------------ 主流程


def main() -> int:
    ap = argparse.ArgumentParser(description="γ 选型双判据表（全治12 固定）")
    ap.add_argument("--reqs", default=(
        "D:/tmp/aijm_caliber_zhilil_backup/post3/aijm_caliber_reqs.json"))
    ap.add_argument("--labels", default=os.path.join(
        HERE, "labels", "anchor50_human.json"))
    ap.add_argument("--manifest", default=os.path.join(
        HERE, "samples", "manifest_anchor50.json"))
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    labels = load_labels(args.labels)
    groups = load_group_rows(args.reqs)
    manifest = json.load(open(args.manifest, encoding="utf-8"))
    names = [i["name"] for i in manifest["inputs"]
             if i["name"] in labels and i["name"] in groups]
    if len(names) != 50:
        print(f"!! 50 组没凑齐（{len(names)}）⇒ 停下。")
        return 2
    caps0 = {n: None for n in names}      # **S0 = 无否决位**（本表固定）

    print("=" * 118)
    print("=== γ 选型双判据表（S0=无否决位 × 全治12 固定）===")
    print("    口径：**合并正本** anchor50_human.json（r2 仅历史参照，不参与判决）")
    print("    判据①：矩阵 ≥0.75 且 对外 ≥0.75；判据②（更硬）：对外四档全可达")
    print("=" * 118)

    rows = []
    for gamma in GAMMAS:
        rows.append(_one_cell(groups, names, labels, caps0, gamma, FULL12,
                              f"γ={gamma} × 全治12"))

    # ---- 归因诊断：对外塌成两档，到底是 γ 的锅还是治地板的锅？✓✓
    diag = [
        (GAMMA_REF, FULL12, "γ=1.0(现制) × 全治12"),
        (GAMMA_REF, [], "γ=1.0(现制) × 不治"),
        (0.0, [], "γ=0.0 × 不治"),
        (0.1, [], "γ=0.1 × 不治"),
    ]
    print()
    print("=" * 118)
    print("=== 归因诊断：对外四档塌缩的锅在哪？（诊断组不参与判决）===")
    print("=" * 118)
    diag_rows = []
    for gamma, floor, tag in diag:
        c = _one_cell(groups, names, labels, caps0, gamma, floor, tag)
        diag_rows.append(c)
        print(f"  {tag:<24} 对外四档 {c['对外四档分布']}"
              f"（缺 {c['对外缺失档'] or '无'}）"
              f"｜对外一致 {c['对外一致率_矩阵线']:.3f}"
              f"｜矩阵上限 {c['矩阵样本内上限']:.3f}")

    print()
    print("=" * 118)
    print("=== 双判据联立可行域：能不能挑一条线同时做到「对外四档全可达」且「一致率双过 0.75」？===")
    print("=" * 118)
    feas_rows = []
    for gamma in GAMMAS:
        spec = _variant(f"g{gamma}", gamma=gamma)
        sc, cov = build_scores(groups, names, spec, FULL12)
        ext = {n for n in names if cov.get(n) is not None and cov[n] >= 0.60}
        best4, front = scan_lines(sc, labels, ext, f"γ={gamma}")
        if best4 is None:
            print(f"  γ={gamma:<6} ⇒ **不存在**「对外四档全可达」的严格单调线"
                  f" ⇒ 判据②与判据①**互斥**（无解）")
            feas_rows.append({"γ": gamma, "存在四档可达线": False,
                              "最优线": None, "对外一致率": None,
                              "矩阵一致率": None, "双判据": False})
            continue
        econs, mcons, thr, d = best4
        both = (econs >= 0.75 and mcons >= 0.75)
        print(f"  γ={gamma:<6} ⇒ 对外四档全可达的最优线："
              f"t_优秀={thr['优秀']:.2f} t_良好={thr['良好']:.2f} t_一般={thr['一般']:.2f}"
              f"｜对外一致 {econs:.3f}｜矩阵一致 {mcons:.3f}"
              f"｜对外分布 {d}｜**双判据 {both}**")
        if front:
            top = front[0]
            print(f"           帕累托前沿（对外一致率, 矩阵一致率）前 5："
                  + "；".join(f"({p[0]:.3f},{p[1]:.3f})" for p in front[:5]))
        feas_rows.append({"γ": gamma, "存在四档可达线": True,
                          "最优线": {k: round(v, 2) for k, v in thr.items()},
                          "对外一致率": econs, "矩阵一致率": mcons,
                          "对外四档分布": d, "双判据": bool(both),
                          "帕累托前沿": [{"对外一致率": p[0], "矩阵一致率": p[1]}
                                     for p in front[:12]]})

    # ---- γ 细扫（找「四档自然全可达」的边界 γ）✓✓
    print()
    print("=" * 118)
    print("=== γ 细扫：找「对外四档**自然**全可达」的边界（用各自的最优线，不额外加约束）===")
    print("=" * 118)
    fine = [0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.85, 0.9, 0.95, 1.0]
    fine_rows = []
    for gamma in fine:
        spec = _variant(f"g{gamma}", gamma=gamma)
        sc, cov = build_scores(groups, names, spec, FULL12)
        ext = {n for n in names if cov.get(n) is not None and cov[n] >= 0.60}
        ceil, thr = ceiling_for(sc, labels, caps0)
        ev = evaluate(sc, labels, caps0, thr, ext, names)
        de = ev["对外"]["档位分布"]
        reach = all(de.get(b, 0) > 0 for b in BANDS)
        c1 = (ev["一致率"] >= 0.75 and ev["对外"]["一致率"] >= 0.75)
        cv = cv_dual(sc, labels, caps0, ext)
        fine_rows.append({
            "γ": gamma, "矩阵上限": ceil, "矩阵一致率": ev["一致率"],
            "CV折外矩阵": cv["折外矩阵"],
            "对外一致率": ev["对外"]["一致率"],
            "CV折外对外": cv["折外对外"],
            "对外四档分布": de, "四档全可达": reach,
            "判据①": bool(c1), "双判据": bool(c1 and reach),
            "线": {k: round(v, 2) for k, v in thr.items()},
        })
        print(f"  γ={gamma:<6} 矩阵上限 {ceil:.3f}｜CV折外矩阵 {cv['折外矩阵']:.3f}"
              f"｜对外 {ev['对外']['一致率']:.3f}（折外 {cv['折外对外']:.3f}）"
              f"｜对外四档 {de}｜四档可达 {reach}"
              f"｜判据① {c1}｜**双判据 {c1 and reach}**")

    # ---- 双判据**联立**可行域（穷举所有线，找同时满足 A+B 的线）✓✓
    print()
    print("=" * 118)
    print("=== 双判据【联立】可行域：穷举**所有**严格单调线，找「四档全可达 且 矩阵≥0.75 且 对外≥0.75」===")
    print("=" * 118)
    joint_rows = []
    for gamma in GAMMAS:
        spec = _variant(f"g{gamma}", gamma=gamma)
        sc, cov = build_scores(groups, names, spec, FULL12)
        ext = {n for n in names if cov.get(n) is not None and cov[n] >= 0.60}
        hs = joint_feasible(sc, labels, ext, gamma, f"γ={gamma}")
        if not hs:
            print(f"  γ={gamma:<6} ⇒ **无解**（不存在同时满足 A+B 的线）")
            joint_rows.append({"γ": gamma, "联立可行": False, "解数": 0})
        else:
            e, mm, thr, d = hs[0]
            print(f"  γ={gamma:<6} ⇒ **有解**（{len(hs)} 条）｜最优："
                  f"t_优秀={thr['优秀']:.2f} t_良好={thr['良好']:.2f} t_一般={thr['一般']:.2f}"
                  f"｜矩阵 {mm:.3f}｜对外 {e:.3f}｜对外四档 {d}")
            joint_rows.append({"γ": gamma, "联立可行": True, "解数": len(hs),
                               "最优线": {k: round(v, 2) for k, v in thr.items()},
                               "矩阵一致率": mm, "对外一致率": e,
                               "对外四档分布": d})

    # ---- ★ 第二杠杆：覆盖率护栏 COVERAGE_FLOOR ✓✓
    print()
    print("=" * 118)
    print("=== ★ 第二杠杆：把「对外四档全可达」这件事的锅，甩给覆盖率护栏 COVERAGE_FLOOR ===")
    print("    （γ=0 / 全治12，线=各 floor 集内的最优严格单调线）")
    print("=" * 118)
    lever_rows = []
    for flr in (0.60, 0.55, 0.50, 0.45, 0.40, 0.35, 0.30):
        spec = _variant("g0", gamma=0.0)
        sc, cov = build_scores(groups, names, spec, FULL12)
        extf = {n for n in names if cov.get(n) is not None and cov[n] >= flr}
        ceilf, thrf = ceiling_for(sc, labels, caps0)
        evf = evaluate(sc, labels, caps0, thrf, extf, names)
        df = evf["对外"]["档位分布"]
        rf = all(df.get(b, 0) > 0 for b in BANDS)
        c1f = (evf["一致率"] >= 0.75 and evf["对外"]["一致率"] >= 0.75)
        hd = {}
        for n in extf:
            hd[labels[n]["band"]] = hd.get(labels[n]["band"], 0) + 1
        print(f"  floor={flr:.2f} 对外 {len(extf):2d} 组｜人工档 {hd}"
              f"｜产品四档 {df}｜矩阵 {evf['一致率']:.3f}"
              f"｜对外 {evf['对外']['一致率']:.3f}"
              f"｜四档可达 {rf}｜判据① {c1f}｜**双判据 {c1f and rf}**")
        lever_rows.append({"floor": flr, "对外组数": len(extf),
                           "对外人工档分布": hd, "对外产品四档": df,
                           "矩阵一致率": evf["一致率"],
                           "对外一致率": evf["对外"]["一致率"],
                           "四档全可达": rf, "判据①": bool(c1f),
                           "双判据": bool(c1f and rf),
                           "线": {k: round(v, 2) for k, v in thrf.items()}})

    # ---- 推荐 ----
    print()
    print("=" * 118)
    print("=== 推荐 ===")
    print("=" * 118)
    ok = [r for r in rows if r["双判据满足"]]
    if ok:
        # 取折外矩阵最高者；并列则取对外四档最宽 / 对外折外最高
        best = sorted(ok, key=lambda r: (-r["CV折外矩阵"], -r["CV折外对外"]))[0]
        print(f"  ★ 满足双判据的格：{[r['γ'] for r in ok]}")
        print(f"  ★ 推荐：**γ={best['γ']}**")
        print(f"      线（三阈值）t_优秀={best['线']['优秀']}｜t_良好={best['线']['良好']}"
              f"｜t_一般={best['线']['一般']}（t_不匹配=0）")
        print(f"      矩阵上限 {best['矩阵样本内上限']:.3f}｜CV 折外 {best['CV折外矩阵']:.3f}"
              f"｜对外一致 {best['对外一致率_矩阵线']:.3f}"
              f"（折外 {best['CV折外对外']:.3f}）")
        print(f"      对外四档分布 {best['对外四档分布']}")
        print(f"      σ2 下沿：矩阵 {best['σ2_上限最小']:.3f}"
              f"｜对外 {best['σ2_对外一致率最小']:.3f}")
        rec = best
    else:
        print("  ★ **无任何 γ 同时满足双判据** ⇒ 必须选『违反哪条最少』的格")
        # 排序：先看判据②（更硬）→ 再看判据①
        cand = sorted(rows, key=lambda r: (
            0 if r["判据②四档全可达"] else 1,
            -(r["CV折外矩阵"] if r["判据②四档全可达"]
              else r["CV折外矩阵"] + r["对外一致率_矩阵线"])))
        rec = cand[0]
        print(f"  ★ 推荐（最优妥协）：**γ={rec['γ']}**")
        print(f"      线 {rec['线']}｜矩阵上限 {rec['矩阵样本内上限']:.3f}"
              f"｜CV 折外 {rec['CV折外矩阵']:.3f}"
              f"｜对外 {rec['对外一致率_矩阵线']:.3f}")
        print(f"      对外四档分布 {rec['对外四档分布']}"
              f"（缺 {rec['对外缺失档'] or '无'}）")
        for r in rows:
            print(f"      γ={r['γ']:<5} 判据① {r['判据①一致率']}"
                  f" 判据② {r['判据②四档全可达']} 双 {r['双判据满足']}")

    print()
    print("  ── 全表（汇总行）──")
    hdr = (f"  {'γ':<6}{'矩阵上限':>9}{'CV折外矩阵':>11}{'对外一致':>9}"
           f"{'对外自拟合上限':>13}{'CV折外对外':>11}{'σ2矩阵下沿':>11}"
           f"{'σ2对外下沿':>11}{'判据①':>8}{'判据②':>8}{'双判据':>9}")
    print(hdr)
    print("  " + "-" * (len(hdr) - 2))
    for r in rows:
        print(f"  {r['γ']:<6}{r['矩阵样本内上限']:>9.3f}{r['CV折外矩阵']:>11.3f}"
              f"{r['对外一致率_矩阵线']:>9.3f}{r['对外一致率_样本内上限']:>13.3f}"
              f"{r['CV折外对外']:>11.3f}{r['σ2_上限最小']:>11.3f}"
              f"{r['σ2_对外一致率最小']:>11.3f}"
              f"{('✔' if r['判据①一致率'] else '✘'):>8}"
              f"{('✔' if r['判据②四档全可达'] else '✘'):>8}"
              f"{('★满足' if r['双判据满足'] else '—'):>9}")
    print()
    for r in rows:
        print(f"  γ={r['γ']:<6} 对外四档分布 {r['对外四档分布']}"
              f"（缺 {r['对外缺失档'] or '无'}）"
              f"｜矩阵分布 {r['矩阵档位分布']}")

    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump({"口径": "合并正本 anchor50_human.json（r2 仅历史参照）",
                       "地板": "全治12", "否决位": "S0（无）",
                       "行": rows, "诊断行": diag_rows,
                       "联立可行域": feas_rows, "细扫": fine_rows, "联立可行": joint_rows, "覆盖率杠杆": lever_rows,
                       "推荐γ": rec["γ"], "推荐线": rec["线"]},
                      f, ensure_ascii=False, indent=1)
        print(f"\n落盘：{args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
