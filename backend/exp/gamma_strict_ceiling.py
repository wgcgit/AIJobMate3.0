"""严格单调档位线下的可达上限 —— 剔除「优秀=良好」的退化解 ✓✓

## 为什么需要这个脚本 ✓ ✓

`exp/scale_recal_experiment.py` 的可达上限用**自由最优线**搜索：允许
`t_优秀 == t_良好`（四档折三档，良好档永不可达）。
治理后基线上 **155 个变体里 129 个的最优线是折三档**、**44 个过线变体里 22 个是折三档** ⇒
「过线数」被退化解虚高，且这些变体的**良好档在产品上根本发不出来**。

本脚本对同一批候选**加硬约束 `t_优秀 > t_良好 > t_一般`**（严格单调）后重算可达上限，
回答：**去掉退化解之后，门槛 1（一致率 ≥0.75）还剩哪些候选？**

- 数据源：治理后基线 `D:/tmp/aijm_caliber_zhilil_backup/post3/aijm_caliber_reqs.json`
- 口径：人工**合并正本** `exp/labels/anchor50_human.json`
- **零 chat 调用**（纯离线重算）；只读既有产物。

## 用法 ✓ ✓

```bash
cd backend
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/gamma_strict_ceiling.py
```
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any, Dict, List, Optional, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from anchor_metrics import (  # noqa: E402
    BAND_LEVEL, assign_band, fit_thresholds, load_labels,
)
from scale_recal_experiment import (  # noqa: E402
    _variant, load_group_rows, recompute,
)

CURVE_KEYS = (5, 4, 3, 2, 1)


def ceiling_strict(scored: List[Tuple[str, float, int]]
                   ) -> Tuple[float, Dict[str, float]]:
    """**严格单调**档位线的可达上限 ✓✓。

    与 `scale_recal_experiment.ceiling_fast` 同款候选集与判据，唯一差别：
    要求 `t_优秀 > t_良好 > t_一般`（**严格**）⇒ 排除折三档退化解。

    命中口径同款：hits(t1,t2,t3) = A(t1) + [B(t2)−B(t1)] + [C(t3)−B(t2)] + D(t3)
    其中 A/B/C = 对应档位标注里「s ≥ x」计数，D = 不匹配档里「s < x」计数。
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
        for i2 in range(i3 + 1, m):          # ⚠️ 严格：t_良好 > t_一般
            t2 = cands[i2]
            if t2 <= t3:
                continue
            base23 = (B[t2] - C1[t2]) + f3
            for i1 in range(i2 + 1, m):      # ⚠️ 严格：t_优秀 > t_良好
                t1 = cands[i1]
                if t1 <= t2:
                    continue
                h = A[t1] - B[t1] + base23
                if h > best_ratio * n:
                    best_ratio = h / n
                    best_thr = {"优秀": t1, "良好": t2, "一般": t3,
                                "不匹配": 0.0}
    return best_ratio, best_thr


CANDIDATES: List[Dict[str, Any]] = [
    {"名": "现制（基线）", "spec": _variant("现制")},
    {"名": "C γ=0.0", "spec": _variant("γ0.0", gamma=0.0)},
    {"名": "C γ=0.05", "spec": _variant("γ0.05", gamma=0.05)},
    {"名": "C γ=0.1", "spec": _variant("γ0.1", gamma=0.1)},
    {"名": "C γ=0.2", "spec": _variant("γ0.2", gamma=0.2)},
    {"名": "C γ=0.3", "spec": _variant("γ0.3", gamma=0.3)},
    {"名": "C γ=0.5", "spec": _variant("γ0.5", gamma=0.5)},
    {"名": "C γ=0.6", "spec": _variant("γ0.6", gamma=0.6)},
    {"名": "C γ=0.65", "spec": _variant("γ0.65", gamma=0.65)},
    {"名": "C γ=0.7", "spec": _variant("γ0.7", gamma=0.7)},
    {"名": "C γ=0.75", "spec": _variant("γ0.75", gamma=0.75)},
    {"名": "C γ=0.8", "spec": _variant("γ0.8", gamma=0.8)},
    {"名": "A must×2.0/nice+×1.0",
     "spec": _variant("A must×2.0/nice+×1.0", k1=2.0, k2=1.0)},
    {"名": "A must×2.0/nice+×0.25",
     "spec": _variant("A must×2.0/nice+×0.25", k1=2.0, k2=0.25)},
    {"名": "B c4=0.75/c3=0.6/c2=0.125/s1逐出",
     "spec": _variant("B", c4=0.75, c3=0.6, c2=0.125, c1=0.0, s1_excl=True)},
    {"名": "B c4=0.85/c3=0.6/c2=0.125/s1逐出",
     "spec": _variant("B", c4=0.85, c3=0.6, c2=0.125, c1=0.0, s1_excl=True)},
]


def main() -> int:
    ap = argparse.ArgumentParser(description="严格单调档位线下的可达上限（离线零调用）")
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

    print("=" * 118)
    print("=== 严格单调档位线（t_优秀 > t_良好 > t_一般）下的可达上限 vs 自由最优线 ===")
    print("=" * 118)
    print(f"{'候选':<30}{'自由上限':>9}{'严格上限':>9}{'差':>7}  "
          f"{'严格线':<44}{'折三档?':>8}")
    print("-" * 118)
    out_rows: List[Dict[str, Any]] = []
    for cand in CANDIDATES:
        spec = cand["spec"]
        scored = []
        for n in names:
            s, _c = recompute(groups[n], spec)
            if s is None:
                continue
            scored.append((n, s, BAND_LEVEL[labels[n]["band"]]))
        loose_thr, loose = fit_thresholds(scored)
        strict, strict_thr = ceiling_strict(scored)
        folded = abs(loose_thr["优秀"] - loose_thr["良好"]) < 1e-9
        print(f"{cand['名']:<30}{loose:>9.3f}{strict:>9.3f}{strict - loose:>7.3f}  "
              f"{str({k: round(v, 2) for k, v in strict_thr.items()}):<44}"
              f"{('是' if folded else '否'):>8}")
        # 严格线下的失配（假升/假杀）
        up, down = [], []
        for n, s, lv in scored:
            b = assign_band(s, strict_thr)
            hb = [k for k, v in BAND_LEVEL.items() if v == lv][0]
            if b != hb:
                (up if BAND_LEVEL.get(b, 0) > lv else down).append(n)
        out_rows.append({
            "候选": cand["名"], "自由上限": loose, "严格上限": strict,
            "自由线": loose_thr, "严格线": strict_thr,
            "自由线折三档": folded,
            "严格线假升": up, "严格线假杀": down,
        })

    print("\n（自由上限 = 现制口径的「可达上限」；严格上限 = 禁止优秀=良好后的真上限）")
    print("⇒ 门槛 1（一致率 ≥0.75）在**严格单调**口径下仍可达的候选：")
    ok = [r for r in out_rows if r["严格上限"] >= 0.75]
    for r in ok:
        print(f"    {r['候选']}: 严格上限 {r['严格上限']:.3f} "
              f"假升 {len(r['严格线假升'])} 假杀 {len(r['严格线假杀'])}")
    if not ok:
        print("    （无）")

    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(out_rows, f, ensure_ascii=False, indent=1)
        print(f"\n落盘：{args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
