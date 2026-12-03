"""锚定集指标 —— 门槛 4 的那三个数 ✓ ✓

PRD §上线门槛：「锚定集 50 组完成双人独立标注，
**档位一致率不低于 0.75，排序相关系数不低于 0.7**。
这两个数是初始参数，要用实测回校；未达标时档位开关保持关闭，
只上线分数与矩阵。」

## 这个脚本算五个数 ✓ ✓

| 指标 | 口径 | 门槛 |
|---|---|---|
| **档位一致率** | 有分的组里，产品档位 == 标注档位的比例 | ≥ 0.75 |
| **排序相关系数** | 有分的组里，产品分数与标注档位（序数）的 Spearman | ≥ 0.70 |
| **误报率** | 标注「不匹配」却**出了分**的组占比 | 越低越好（目标 0）|
| **漏报率** | 标注「优秀」却**没出分**的组占比 | 越低越好 |
| **可达上限** | 穷举所有档位线后，档位一致率最高能到多少 | 用来判断「是阈值没调好，还是判得就不行」 |

⚠️ **「可达上限」是关键的那个** ✓ ✓ ——
它把两件事分开：
- 上限够高、当前值低 ⇒ **阈值没调好** ⇒ 回校阈值就能达标 ✓ ✓
- 上限本身就低 ⇒ **判定层判得不对** ⇒ 调阈值救不回来 ✓ ✗

## 用法 ✓ ✓

```bash
.venv/Scripts/python.exe exp/anchor_metrics.py \
    --runs-dir <跑批输出目录> \
    --labels exp/labels/anchor50_model_side.json \
    --out exp/labels/band_thresholds.json
```

⚠️ **没有第二份标注时**，双人一致率那一项是空的 ✓ ✓ —— 那是 U1（主理人标注）✓ ✓。
"""

import argparse
import json
import math
import os
import sys
from collections import Counter
from typing import Dict, List, Optional, Sequence, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

# 档位顺序 —— 从高到低 ✓ ✓
BANDS = ["优秀", "良好", "一般", "不匹配"]
BAND_LEVEL = {b: len(BANDS) - 1 - i for i, b in enumerate(BANDS)}

# 生产默认档位线（`app/services/persistence.py` 同源）
DEFAULT_THRESHOLDS = {"优秀": 80.0, "良好": 60.0, "一般": 40.0}


def _safe(name: str) -> str:
    return "".join(("-" if ch in '/\\:*?"<>|' else ch) for ch in name).strip(". ")


def load_labels(path: str) -> Dict[str, Dict]:
    data = json.load(open(path, encoding="utf-8"))
    return {l["name"]: l for l in data["labels"]}


def load_runs(runs_dir: str, manifest: Dict) -> Dict[str, Dict]:
    """读跑批结果 ⇒ {组名: {score, coverage, ...}} ✓ ✓"""
    out: Dict[str, Dict] = {}
    for it in manifest["inputs"]:
        path = os.path.join(runs_dir, f"{_safe(it['name'])}.json")
        if not os.path.exists(path):
            continue
        data = json.load(open(path, encoding="utf-8"))
        run = (data.get("逐次") or [{}])[0]
        out[it["name"]] = {
            "score": run.get("score"),
            "coverage": run.get("coverage"),
            "requirement_count": run.get("requirement_count"),
            "evidence_count": run.get("evidence_count"),
            "judgements": run.get("judgements") or {},
            "requirement_texts": run.get("requirement_texts") or {},
            "traces": run.get("traces") or {},
        }
    return out


def assign_band(score: Optional[float], thresholds: Dict[str, float]) -> Optional[str]:
    """与 `app/services/scoring.assign_band` **同口径** ✓ ✓

    ⚠️ 低于所有档位线 ⇒ 落**最低档**（不匹配）✓ ✓
    ⇒ **不许**把 25 分说成「一般」✓ ✗ —— 那是把不相干的人说成还行 ✓ ✗。
    """
    if score is None:
        return None
    for name, thr in sorted(thresholds.items(), key=lambda kv: -kv[1]):
        if score >= thr:
            return name
    return min(thresholds, key=lambda k: thresholds[k]) if thresholds else None


def spearman(xs: Sequence[float], ys: Sequence[float]) -> Optional[float]:
    """Spearman 秩相关 ✓ ✓（并列取平均秩 ✓ ✓）"""
    n = len(xs)
    if n < 3:
        return None

    def ranks(values: Sequence[float]) -> List[float]:
        order = sorted(range(len(values)), key=lambda i: values[i])
        r = [0.0] * len(values)
        i = 0
        while i < len(order):
            j = i
            while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
                j += 1
            avg = (i + j) / 2 + 1
            for k in range(i, j + 1):
                r[order[k]] = avg
            i = j + 1
        return r

    rx, ry = ranks(xs), ranks(ys)
    mx, my = sum(rx) / n, sum(ry) / n
    num = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    dx = math.sqrt(sum((a - mx) ** 2 for a in rx))
    dy = math.sqrt(sum((b - my) ** 2 for b in ry))
    if dx == 0 or dy == 0:
        return None
    return num / (dx * dy)


def fit_thresholds(
    scored: List[Tuple[str, float, int]],
) -> Tuple[Dict[str, float], float]:
    """穷举档位线 ⇒ **让档位一致率最高**的那一组 ✓ ✓

    `scored` = [(组名, 分数, 标注档位的序数)] ✓ ✓。

    ⚠️ **只在这批有分的组上拟合** ✓ ✓
    ⇒ 没分的组**没有档位可比** ✓ ✓（PRD：覆盖度不足不出分档 ✓ ✓）
    ⇒ 那些组归「覆盖度护栏」管，不归「档位」管 ✓ ✓。

    ⚠️ **只动三档线，不动「不匹配」那档** ✓ ✓ ——
    「不匹配」是**兜底档**，它的线取 0（或最低分）⇒ 剩下的都落它 ✓ ✓。
    """
    if not scored:
        return {}, 0.0

    scores = sorted({s for _, s, _ in scored})
    best = ({}, 0.0)
    # 三条线 ⇒ 从候选分数里挑（含 0 与最高分之上）
    cands = [0.0] + scores + [max(scores) + 1.0]
    for t3 in cands:
        for t2 in cands:
            if t2 < t3:
                continue
            for t1 in cands:
                if t1 < t2:
                    continue
                thresholds = {"优秀": t1, "良好": t2, "一般": t3, "不匹配": 0.0}
                hit = 0
                for _, s, lvl in scored:
                    band = assign_band(s, thresholds)
                    if band is None:
                        continue
                    if BAND_LEVEL.get(band, -1) == lvl:
                        hit += 1
                ratio = hit / len(scored)
                if ratio > best[1]:
                    best = (thresholds, ratio)
    return best


def _agreement(
    scored: List[Tuple[str, float, int]],
    thresholds: Dict[str, float],
) -> Tuple[int, int, float, Optional[float]]:
    """(命中数, 参与组数, 一致率, ρ) ✓ ✓ —— 子集统计复用它 ✓ ✓"""
    hit = sum(1 for _, s, lvl in scored
              if BAND_LEVEL.get(assign_band(s, thresholds), -1) == lvl)
    agree = hit / len(scored) if scored else 0.0
    rho = spearman([s for _, s, _ in scored], [float(l) for _, _, l in scored])
    return hit, len(scored), agree, rho


def split_blind(
    scored: List[Tuple[str, float, int]],
    unscored: List[Tuple[str, int]],
    labels: Dict[str, Dict],
) -> Tuple[List[Tuple[str, float, int]], List[Tuple[str, int]]]:
    """拆出「**纯盲标**」的子集 ✓ ✓

    ⚠️ **标注之前已经见过本产品分数**的组 ⇒ 不算盲标 ✓ ✗
    ⇒ 结论必须能在**纯盲标子集**上复现，才算数 ✓ ✓。
    """
    blind_scored = [t for t in scored if not labels[t[0]].get("seen_score")]
    blind_unscored = [t for t in unscored if not labels[t[0]].get("seen_score")]
    return blind_scored, blind_unscored


def main() -> None:
    ap = argparse.ArgumentParser(description="锚定集指标")
    ap.add_argument("--runs-dir", required=True, help="跑批结果目录")
    ap.add_argument("--manifest",
                    default=os.path.join(HERE, "samples", "manifest_anchor50.json"))
    ap.add_argument("--labels",
                    default=os.path.join(HERE, "labels", "anchor50_model_side.json"))
    ap.add_argument("--labels-b", default="", help="第二份标注（双人一致率用）")
    ap.add_argument("--out", default="", help="把回校出的档位线写到这个文件")
    args = ap.parse_args()

    manifest = json.load(open(args.manifest, encoding="utf-8"))
    labels = load_labels(args.labels)
    runs = load_runs(args.runs_dir, manifest)

    names = [i["name"] for i in manifest["inputs"] if i["name"] in labels]
    scored: List[Tuple[str, float, int]] = []
    unscored: List[Tuple[str, int]] = []

    for name in names:
        lab = labels[name]
        lvl = BAND_LEVEL[lab["band"]]
        run = runs.get(name)
        if not run or run["score"] is None:
            unscored.append((name, lvl))
            continue
        scored.append((name, run["score"], lvl))

    print("=" * 68)
    print("=== 锚定集指标（门槛 4）===")
    print("=" * 68)
    print(f"组数            : {len(names)}")
    print(f"出分            : {len(scored)}")
    print(f"未出分          : {len(unscored)}（覆盖度不足 ⇒ 按 PRD 不出分档）")
    print(f"标注档位分布    : {dict(Counter(labels[n]['band'] for n in names))}")

    # ---- 1. 档位一致率（当前档位线）✓ ✓
    cur = DEFAULT_THRESHOLDS
    hit = sum(1 for _, s, lvl in scored
              if BAND_LEVEL.get(assign_band(s, cur), -1) == lvl)
    agree_now = hit / len(scored) if scored else 0.0
    print(f"\n--- ① 档位一致率（当前档位线 {cur}）---")
    print(f"  一致            : {hit} / {len(scored)} = **{agree_now:.3f}**"
          f"（门槛 ≥0.75 ⇒ {'达标' if agree_now >= 0.75 else '**不达标**'}）")

    # ---- 2. 排序相关系数 ✓ ✓
    rho = spearman([s for _, s, _ in scored], [float(l) for _, _, l in scored])
    rho_txt = f"{rho:.3f}" if rho is not None else "N/A（样本太少）"
    ok_rho = rho is not None and rho >= 0.70
    print(f"\n--- ② 排序相关系数（Spearman）---")
    print(f"  ρ = **{rho_txt}**（门槛 ≥0.70 ⇒ {'达标' if ok_rho else '**不达标**'}）")

    # ---- 3. 误报 / 漏报 ✓ ✓
    #
    # ⚠️ **口径** ✓ ✓：
    #   - **误报** = 标注「不匹配」**却出了分** ✓ ✓
    #     （没出分的那些不是误报 —— 它们被**覆盖度护栏**挡住了 ✓ ✓）
    #   - **漏报** = 标注「优秀」**却没出分** ✓ ✓
    false_pos = [(n, s) for n, s, l in scored if l == BAND_LEVEL["不匹配"]]
    miss_strong = [(n, l) for n, l in unscored if l == BAND_LEVEL["优秀"]]
    blocked = sum(1 for n, l in unscored if l == BAND_LEVEL["不匹配"])
    print(f"\n--- ③ 覆盖度护栏的两头 ---")
    print(f"  标注「不匹配」却出分: {len(false_pos)} 组"
          f" ⇒ 误报率 {len(false_pos) / len(names):.3f}")
    if false_pos:
        for n, _ in false_pos:
            print(f"      ⚠️ {n}")
    print(f"  标注「不匹配」但被覆盖度护栏挡住（没出分）: {blocked} 组 ✓ ✓")
    print(f"  标注「优秀」却没出分: {len(miss_strong)} 组"
          f" ⇒ 漏报率 {len(miss_strong) / len(names):.3f}")
    if miss_strong:
        for n, _ in miss_strong:
            print(f"      ⚠️ {n}")

    # ---- 4. 可达上限 + 回校档位线 ✓ ✓
    thresholds, ceiling = fit_thresholds(scored)
    print(f"\n--- ④ 档位一致率的**可达上限**（穷举档位线）---")
    print(f"  上限 = **{ceiling:.3f}**")
    if ceiling >= 0.75:
        print(f"  ⇒ 上限够高 ⇒ **是档位线没调好** ⇒ 回校就能达标 ✓ ✓")
    else:
        print(f"  ⇒ 上限本身不到 0.75 ⇒ **判定层判得不对** ⇒ 调档位线救不回来 ✓ ✗")
    if thresholds:
        print(f"  回校出的档位线: "
              f"{ {k: round(v, 2) for k, v in thresholds.items()} }")

    # ---- 4b. PRD §参数表的分位档位线（80 / 50 / 25）✓ ✓
    #
    # ⚠️ **分位线是「按分数分布切」的，不是「按标注切」的** ✓ ✓
    # ⇒ 它是 PRD §参数表写的那条路 ✓ ✓
    # ⇒ **但锚定集里有 42% 的组没出分** ⇒ 分位数只在「出分的那些组」上算 ✓ ✗
    #    ⇒ **有条件偏差** ✓ ✓ ⇒ 所以两个都报，让主理人看清楚差在哪 ✓ ✓。
    pct_thresholds = None
    if scored:
        ss = sorted(s for _, s, _ in scored)

        def pct(p: float) -> float:
            k = max(1, math.ceil(p / 100 * len(ss)))
            return ss[k - 1]

        pct_thresholds = {"优秀": pct(80), "良好": pct(50), "一般": pct(25),
                          "不匹配": 0.0}
        pct_hit = sum(1 for _, s, lvl in scored
                      if BAND_LEVEL.get(assign_band(s, pct_thresholds), -1) == lvl)
        pct_ratio = pct_hit / len(scored)
        print(f"\n--- ④b PRD §参数表的**分位档位线**（80/50/25）---")
        print(f"  档位线: { {k: round(v, 2) for k, v in pct_thresholds.items()} }")
        print(f"  一致率 = {pct_hit} / {len(scored)} = **{pct_ratio:.3f}**")
        print(f"  ⚠️ 分位线只在**出分的组**上算 ⇒ 这批组本来就是「同族/近邻」那一头 ⇒ "
              f"分位被压低 ✓ ✓")

    # ---- 5. 双人一致率（有第二份标注才有）✓ ✓
    if args.labels_b and os.path.exists(args.labels_b):
        labels_b = load_labels(args.labels_b)
        common = [n for n in names if n in labels_b]
        same = sum(1 for n in common
                   if labels_b[n]["band"] == labels[n]["band"])
        print(f"\n--- ⑤ 双人标注一致率 ---")
        print(f"  {same} / {len(common)} = **{same / len(common):.3f}**")
        empty = [n for n in common if not labels_b[n].get("band")]
        if empty:
            print(f"  ⚠️ **第二份还有 {len(empty)} 组没标** ⇒ 一致率被拉低了 ✓ ✓")
            print(f"     （空档位算「不一致」✓ ✓ —— 标完再算才有意义）✓ ✓")
    else:
        print(f"\n--- ⑤ 双人标注一致率 ---")
        print(f"  ⚠️ 没有第二份标注 ⇒ 算不了（那是 U1：主理人标注）✓ ✓")

    # ---- 6. 盲 / 非盲子集 ✓ ✓
    #
    # ⚠️ **为什么要拆** ✓ ✓：
    # 标注之前**已经见过本产品分数**的那几组 ⇒ 不算盲标 ✓ ✗
    # ⇒ 结论必须能在**纯盲标子集**上复现，才算数 ✓ ✓。
    seen_names = [n for n in names if labels[n].get("seen_score")]
    blind_scored, blind_unscored = split_blind(scored, unscored, labels)
    hit_b, n_b, agree_b, rho_b = _agreement(blind_scored, cur)
    print(f"\n--- ⑥ 盲 / 非盲子集（标注前见过产品分数的要单独看）✓ ✓ ---")
    print(f"  见过分数（不算盲）: {len(seen_names)} 组"
          f" ⇒ {', '.join(seen_names) if seen_names else '（无）'} ✓ ✓")
    print(f"  **纯盲标子集**: {len(blind_scored) + len(blind_unscored)} 组"
          f"（出分 {len(blind_scored)}）✓ ✓")
    print(f"  一致率 = {hit_b} / {n_b} = **{agree_b:.3f}**"
          f"（门槛 ≥0.75 ⇒ {'达标' if agree_b >= 0.75 else '**不达标**'}）")
    rho_b_txt = f"{rho_b:.3f}" if rho_b is not None else "N/A（样本太少）"
    print(f"  ρ = **{rho_b_txt}**（门槛 ≥0.70 ⇒ "
          f"{'达标' if (rho_b is not None and rho_b >= 0.70) else '**不达标**'}）")
    if n_b and len(seen_names):
        verdict = "一样不达标 ✓ ✓ ⇒ 结论**不是**被那几组带偏的 ✓ ✓" \
            if (agree_b < 0.75 and agree_now < 0.75) else "⚠️ 子集与全量结论**不一致** ⚠️"
        print(f"  ⇒ 全量 {agree_now:.3f} vs 纯盲 {agree_b:.3f} ⇒ {verdict}")
        _, ceil_b = fit_thresholds(blind_scored)
        print(f"  纯盲子集的**可达上限** = {ceil_b:.3f}"
              f" ⇒ {'上限也够高 ⇒ 是档位线没调好 ✓ ✓' if ceil_b >= 0.75 else '**上限本身不到 0.75** ⇒ 调档位线也救不回来 ✓ ✗'}")

    if args.out and thresholds:
        payload = {
            "说明": (
                "**锚定集回校出的档位线** ✓ ✓ —— 由 `exp/anchor_metrics.py` 穷举拟合 ✓ ✓。"
                "⚠️ **只在这批锚定集的分数分布上拟合** ✓ ✓ ⇒ 换一批 JD/简历就可能不适用 ✓ ✓。"
                "⚠️ **档位开关默认关着** ✓ ✓（PRD：锚定集未达标前只上线分数与矩阵 ✓ ✓）。"
            ),
            "来源": {
                # ⚠️ **不记本机路径** ✓ ✓ —— 仓库里不留盘符 ✓ ✓
                # （`tests/test_repo_hygiene.py` 会扫 ✓ ✓）
                "labels": os.path.basename(args.labels),
                "组数": len(scored),
                "上游": "冻结的（走缓存）⇒ 换一批上游数字就会变 ✓ ✓",
            },
            "档位线": {k: round(v, 2) for k, v in thresholds.items()},
            "分位档位线（PRD 80/50/25）": (
                {k: round(v, 2) for k, v in pct_thresholds.items()}
                if pct_thresholds else None),
            "分位档位线的一致率": round(pct_ratio, 4) if pct_thresholds else None,
            "回校后的档位一致率": round(ceiling, 4),
            "当前档位一致率": round(agree_now, 4),
            "排序相关系数": round(rho, 4) if rho is not None else None,
        }
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        print(f"\n已写出: {args.out}")


if __name__ == "__main__":
    sys.path.insert(0, ROOT)
    main()
