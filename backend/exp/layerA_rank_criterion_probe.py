# -*- coding: utf-8 -*-
"""**层 A 的 ρ 判据口径探针** —— 并列到底吃掉了多少（纯离线、零 chat、零 DB 写）✓✓

## 为什么要有这个脚本 ✓✓

主理人待办 §14.5-4：**留出集的「主判定」大概率不过，要不要改判据口径** ✓✓
⇒ 主判定 = **层 A 的 ρ ≥ 0.70**；按定稿格在 50 组锚定集上实测：
**层 A 17 组、一致率 0.8235（✓ 过 0.75）、ρ 0.3647（✗ 差很多）** ✓✓
⇒ 换 γ、换臂都治不了 ⇒ 问题是「**判据口径**」还是「**排序能力**」？**要分清** ✓✓

## 这个脚本分什么 ✓✓

层 A = 覆盖度 ≥ 0.60 的组（17 组）⇒ 人工档分布 **优秀 11 / 良好 4 / 一般 2** ✓✓
⇒ **64.7% 的组并列在最高档** ⇒ **Spearman ρ 天生被并列压低** ✓✓
⇒ 所以要同时算三个口径，才能分清「判据不公平」和「排序真不行」：

| 口径 | 是什么 | 并列敏感吗 |
|---|---|---|
| **ρ（Spearman）** | 秩相关（现有判据） | **敏感** ⇒ 并列吃分 ✓ ✗ |
| **τ-b（Kendall，并列校正）** | 成对次序一致（并列算 0.5） | 较宽容 ✓ ✓ |
| **重排一致率（层内重排口径）** | 只看**人工档不同**的对，产品顺序对不对 | **完全不敏感** ✓✓ |

⇒ 「层 A 内重排」口径 = **只在人工真正分出档的对上，产品的先后顺序对不对**
⇒ 这是**最贴近「判得准不准」本意**的口径（并列的对本来就没有先后可判）✓✓

## ⚠️ 口径纪律 ✓✓

* **同一把尺子**：定稿格（判定层六件 × γ=0 × 护栏 0.40）✓✓
* **同一份判决**：`exp/labels/anchor50_human.json`（合并正本）✓✓
* **上限（ceiling）**：把产品分数造成「人工档 + 一点点」= 完美排序 ⇒
  各口径能拿到的最高分 ⇒ **用来判「0.70 原理上可达吗」** ✓✓
  （ρ 的上限应落在 **0.8467** 附近 ⇒ 若对得上，说明这套口径算对了 ✓✓）
* **留出集 60 组不参与**（盲评未回 ⇒ 没有人工档可比）✓✓

## 用法 ✓✓

```bash
cd backend
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/layerA_rank_criterion_probe.py \
  --reqs "<六件探针产物>/aijm_caliber_reqs.json" \
  --out exp/holdout/layerA_rank_criterion.json
```
"""
from __future__ import annotations

import argparse
import itertools
import json
import os
import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import aijm_paths  # noqa: E402
from anchor_metrics import load_labels, spearman  # noqa: E402
from scale_recal_experiment import (  # noqa: E402
    _variant,
    load_group_rows,
    recompute,
)


def kendall_tau_b(xs: Sequence[float], ys: Sequence[float]) -> Optional[float]:
    """Kendall τ-b（并列校正）✓✓"""
    n = len(xs)
    if n < 2:
        return None
    con = dis = tx = ty = 0
    for i, j in itertools.combinations(range(n), 2):
        dx = xs[i] - xs[j]
        dy = ys[i] - ys[j]
        if dx == 0 and dy == 0:
            continue
        if dx == 0:
            tx += 1
        elif dy == 0:
            ty += 1
        else:
            if (dx > 0) == (dy > 0):
                con += 1
            else:
                dis += 1
    denom = ((con + dis + tx) * (con + dis + ty)) ** 0.5
    if denom == 0:
        return None
    return (con - dis) / denom


def reordering_rate(xs: Sequence[float],
                    ys: Sequence[float]) -> Dict[str, Any]:
    """**层内重排口径**：只看人工档**不同**的对，产品先后顺序对不对 ✓✓

    * 可比对 = 人工档不同的对（并列的对没有先后可判）✓✓
    * 人工并列的对 → **不计分**（不是错，也不是对）✓✓
    """
    n = len(xs)
    pairs = comparable = correct = 0
    for i, j in itertools.combinations(range(n), 2):
        pairs += 1
        if ys[i] == ys[j]:
            continue
        comparable += 1
        if (xs[i] > xs[j]) == (ys[i] > ys[j]):
            correct += 1
    return {
        "总对数": pairs,
        "可比对数": comparable,
        "可比占比": round(comparable / pairs, 4) if pairs else None,
        "重排一致率": round(correct / comparable, 4) if comparable else None,
    }


def ceilings(levels: Sequence[float]) -> Dict[str, Any]:
    """**完美排序**下的各口径上限 ⇒ 判「阈值原理上可达吗」✓✓

    造 x = level + 极小序号项 ⇒ 产品顺序与人工档完全一致（并列内部任意）✓✓
    ⇒ 这是任何算法在本构成下能拿到的最高分 ✓✓
    """
    n = len(levels)
    xs = [float(l) + i * 1e-6 for i, l in enumerate(levels)]
    ys = [float(l) for l in levels]
    return {
        "rho": spearman(xs, ys),
        "tau_b": kendall_tau_b(xs, ys),
        "重排": reordering_rate(xs, ys),
    }


def subset_metrics(scored: Sequence[Tuple[str, float, float]]) -> Dict[str, Any]:
    """scored = [(name, 产品分, 人工档 level)] ✓✓"""
    if len(scored) < 3:
        return {"n": len(scored), "说明": "样本太小"}
    xs = [s for _n, s, _l in scored]
    ys = [float(l) for _n, _s, l in scored]
    out: Dict[str, Any] = {
        "n": len(scored),
        "人工档分布": _band_dist(scored),
        "rho": _r(spearman(xs, ys)),
        "tau_b": _r(kendall_tau_b(xs, ys)),
    }
    out.update(reordering_rate(xs, ys))
    ceil = ceilings(ys)
    out["上限"] = {"rho": _r(ceil["rho"]), "tau_b": _r(ceil["tau_b"]),
                   "重排一致率": ceil["重排"]["重排一致率"],
                   "可比对数": ceil["重排"]["可比对数"]}
    return out


def _r(v: Optional[float]) -> Optional[float]:
    return None if v is None else round(float(v), 4)


def _band_dist(scored: Sequence[Tuple[str, float, float]],
               labels: Optional[Dict[str, Dict]] = None) -> Dict[str, int]:
    out = {"不匹配": 0, "一般": 0, "良好": 0, "优秀": 0}
    for _n, _s, lvl in scored:
        for band, lv in (("不匹配", 0), ("一般", 1), ("良好", 2), ("优秀", 3)):
            if int(lvl) == lv:
                out[band] += 1
    return out


def main() -> int:
    ap = argparse.ArgumentParser(
        description="层 A 的 ρ 判据口径探针（并列吃掉了多少）")
    ap.add_argument("--reqs", default=os.path.join(
        aijm_paths.artifact_dir("Final"), "A56", "aijm_caliber_reqs.json"),
        help="六件判定层的探针 reqs JSON（绝对路径由命令行传入）")
    ap.add_argument("--labels", default=aijm_paths.human_labels())
    ap.add_argument("--manifest",
                    default=os.path.join(HERE, "samples", "manifest_anchor50.json"))
    ap.add_argument("--gamma", type=float, default=0.0)
    ap.add_argument("--floor", type=float, default=0.40)
    ap.add_argument("--layer-a", type=float, default=0.60,
                    help="层 A 的覆盖度门槛（留出集抽样口径 = 0.60）")
    ap.add_argument("--out", default=os.path.join(
        HERE, "holdout", "layerA_rank_criterion.json"))
    args = ap.parse_args()

    labels = load_labels(args.labels)
    manifest = json.load(open(args.manifest, encoding="utf-8"))
    groups = load_group_rows(args.reqs)
    names = [i["name"] for i in manifest["inputs"]
             if i["name"] in labels and i["name"] in groups]
    if len(names) != len(manifest["inputs"]):
        print(f"!! 组数不齐（{len(names)}/{len(manifest['inputs'])}）⇒ 停下")
        return 2

    spec = _variant(f"γ={args.gamma}", gamma=args.gamma)
    sc = {n: recompute(groups[n], spec) for n in names}
    rows = [(n, sc[n][0], labels[n]["level"]) for n in names
            if sc[n][0] is not None]
    cov = {n: sc[n][1] for n in names}

    layerA = [(n, s, l) for n, s, l in rows if cov[n] >= args.layer_a]
    layerB = [(n, s, l) for n, s, l in rows
              if args.floor <= cov[n] < args.layer_a]
    layerC = [(n, s, l) for n, s, l in rows if cov[n] < args.floor]
    ext = [(n, s, l) for n, s, l in rows if cov[n] >= args.floor]

    out = {
        "说明": "层 A 的 ρ 判据口径探针（并列吃掉了多少；纯离线、零 chat、零 DB 写）",
        "口径": {
            "定稿格": f"判定层六件 × γ={args.gamma} × 护栏 {args.floor}",
            "层A定义": f"覆盖度 ≥ {args.layer_a}",
            "层B定义": f"{args.floor} ≤ 覆盖度 < {args.layer_a}",
            "层C定义": f"覆盖度 < {args.floor}",
            "人工正本": os.path.basename(args.labels),
            "三个口径": "ρ（Spearman，敏感于并列）/ τ-b（Kendall 并列校正）/ "
                        "重排一致率（只看人工档不同的对）",
            "上限": "把产品分造成「人工档 + 极小序号」= 完美排序 ⇒ 各口径的理论上界",
        },
        "层A": subset_metrics(layerA),
        "层B": subset_metrics(layerB),
        "层C": subset_metrics(layerC),
        "对外集": subset_metrics(ext),
        "矩阵50": subset_metrics(rows),
    }
    out_path = os.path.abspath(args.out)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)

    print(f"[写出] {out_path}")
    for key in ("层A", "层B", "层C", "对外集", "矩阵50"):
        m = out[key]
        print(f"[{key}] n={m['n']} 人工档={m.get('人工档分布')}")
        print(f"    ρ={m.get('rho')} (上限 {m.get('上限',{}).get('rho')}) "
              f"τ-b={m.get('tau_b')} (上限 {m.get('上限',{}).get('tau_b')})")
        print(f"    重排一致率={m.get('重排一致率')} "
              f"(可比对 {m.get('可比对数')}/{m.get('总对数')}, "
              f"可比占比 {m.get('可比占比')})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
