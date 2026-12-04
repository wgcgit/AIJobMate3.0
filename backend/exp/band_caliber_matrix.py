"""**档位一致率的二维矩阵** —— 「覆盖度护栏」× 「s=1 那一桶」✓ ✓

## 这脚本干什么 ✓ ✓

前面几轮实测把「一致率上不去」的原因测到了两个**互相独立**的机制上 ✓ ✓：

| 机制 | 是什么 | 出处 |
|---|---|---|
| **A：覆盖度护栏** | 覆盖度 < 0.60 ⇒ 整组**不出分** ⇒ ⇒ **31 个跨族组被整组剔除** ⇒ ⇒ 一致率只在 19 组「最容易」的组上算 ⇒ ⇒ **幸存者偏差** ⚠️⚠️ | §3.6 / §3.8 |
| **B：s=1 那一桶** | 131 条 s=1 进 J、占分母、**贡献 0** ⇒ ⇒ 纯拉分 ≈ 6.4 分 | §3.6 / §3.7 |

⇒ ⇒ **两者是乘法关系**（护栏砍掉多少组、桶里有多少权重）⇒ ⇒
⇒ ⇒ **本脚本把它们交叉起来算 2×3 矩阵** ⇒ ⇒ **哪个组合能把一致率推过 0.75** ✓ ✓

| | **c 现状** | **k s=1⇒s=2** | **l s=1⇒未证明** |
|---|---|---|---|
| **有护栏**（覆盖度 ≥0.60 才出分） | 现状 | | |
| **无护栏**（矩阵分，一律出分） | | | |

## 用法 ✓ ✓

```bash
cd backend
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/band_caliber_matrix.py
```

⚠️ **零模型调用** ✓ ✓ —— 上游走缓存、判定结果读探针跑批产物 ✓ ✓。

⚠️ **权重走线上同一条链路**（`compute_weights` → `apply_must_floor`）✓ ✓
⇒ ⇒ **离线重算与探针逐位一致**（脚本自己会校验并报出来）✓ ✓
"""

from __future__ import annotations

import json
import os
import sys
from collections import defaultdict
from typing import Any, Dict, List, Optional, Tuple

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from exp.score_attribution import load_group_weights  # noqa: E402

_ORDER = ["不匹配", "一般", "良好", "优秀"]

BAND_LINES: Dict[str, Dict[str, float]] = {
    "判定包线 80/60/40": {"优秀": 80.0, "良好": 60.0, "一般": 40.0, "不匹配": 0.0},
    "PRD 分位线 57.65/45.15/33.14": {"优秀": 57.65, "良好": 45.15,
                                   "一般": 33.14, "不匹配": 0.0},
    "回校线 27.22/27.22/0（拟合的）": {"优秀": 27.22, "良好": 27.22,
                                      "一般": 0.0, "不匹配": 0.0},
}

COVERAGE_FLOOR = 0.60


def assign_band(score: Optional[float],
                lines: Dict[str, float]) -> Optional[str]:
    if score is None:
        return None
    for name in ("优秀", "良好", "一般"):
        if score >= lines[name]:
            return name
    return "不匹配"


def is_unmentioned_gate(item: Dict[str, Any]) -> bool:
    """**门槛「未提及」的项不进 J**（`scoring._is_unmentioned_gate`）✓ ✓。

    ⚠️ 少这一条 ⇒ 覆盖度会偏高 ⇒ ⇒ 离线重算与线上对不上 ✓ ✗
    """
    return bool(item.get("is_gate")) and item.get("gate_state") == "未提及"


def aggregate_offline(items: List[Dict[str, Any]],
                      mode: str,
                      use_floor: bool) -> Tuple[Optional[float], float, int]:
    """**同一条聚合公式**（`scoring.aggregate`）的离线实现 ✓ ✓。

    `mode`：`c`（现状）/ `k`（s=1⇒s=2）/ `l`（s=1⇒简历未证明）
    `use_floor`：True ⇒ 覆盖度 < 0.60 不出分；False ⇒ 一律出矩阵分 ✓ ✓
    """
    total_w = sum(i["w"] for i in items)
    if total_w <= 0:
        return None, 0.0, 0

    judged: List[Dict[str, Any]] = []
    for i in items:
        s = i.get("s")
        if s is None:
            continue                                   # 简历未证明
        if is_unmentioned_gate(i):
            continue                                   # 门槛未提及 ⇒ 不进 J
        if s == 1 and mode == "k":
            s = 2
        elif s == 1 and mode == "l":
            continue                                   # 改成未证明 ⇒ 不进 J
        judged.append({**i, "s": s})

    judged_w = sum(i["w"] for i in judged)
    coverage = judged_w / total_w if total_w else 0.0
    if judged_w <= 0:
        return None, coverage, 0
    acc = sum(i["w"] * ((i["s"] - 1) / 4.0) for i in judged)
    raw = 100.0 * acc / judged_w
    score = raw if (not use_floor or coverage >= COVERAGE_FLOOR) else None
    return score, coverage, len(judged)


def main() -> int:
    here = os.path.dirname(os.path.abspath(__file__))
    tmp = os.path.expandvars(r"%TEMP%")
    dump_path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
        tmp, "aijm_caliber", "aijm_caliber_reqs_baseline.json")
    manifest_path = os.path.join(here, "samples", "manifest_anchor50.json")
    labels_path = os.path.join(here, "labels", "anchor50_model_side.json")
    probe_path = os.path.join(os.path.dirname(dump_path),
                              "aijm_caliber_probe_baseline.json")

    with open(dump_path, encoding="utf-8") as f:
        rows = json.load(f)
    with open(labels_path, encoding="utf-8") as f:
        labels = {x["name"]: x for x in (json.load(f).get("labels") or [])}
    with open(probe_path, encoding="utf-8") as f:
        probe_rows = {r["name"]: r for r in (json.load(f).get("rows") or [])}

    weights = load_group_weights(manifest_path)

    by_group: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for r in rows:
        w = weights.get((r.get("组"), r.get("req_code")))
        if w is None:
            continue
        by_group[r.get("组")].append({
            "w": w,
            "s": r.get("score"),
            "state": r.get("state"),
            "is_gate": bool(r.get("is_gate")),
            "gate_state": r.get("gate_state"),
        })

    # ---- 校验：离线重算 vs 探针现状 ✓ ✓
    mism = []
    for g, items in by_group.items():
        sc, _cov, _n = aggregate_offline(items, "c", True)
        ps = (probe_rows.get(g) or {}).get("现状分数")
        if ps is None and sc is None:
            continue
        if ps is None or sc is None or abs(ps - sc) > 0.05:
            mism.append((g, ps, sc))
    print(f"**离线重算 vs 探针现状**：不一致 {len(mism)} / {len(by_group)} 组"
          f" ⇒ ⇒ {'✓ 逐位对得上' if not mism else '⚠️ 还有偏差'}")
    for g, ps, sc in mism[:6]:
        print(f"    {g}　探针={ps}　离线={sc}")
    print()

    # ---- 2×3 矩阵 ✓ ✓
    res: Dict[str, Dict[str, Any]] = {}
    for floor_name, use_floor in (("有护栏", True), ("无护栏", False)):
        for mode, mode_name in (("c", "c 现状"), ("k", "k s=1⇒s=2"),
                                ("l", "l s=1⇒未证明")):
            scores: Dict[str, Optional[float]] = {}
            for g, items in by_group.items():
                sc, cov, _n = aggregate_offline(items, mode, use_floor)
                scores[g] = sc
            key = f"{floor_name} / {mode_name}"
            entry: Dict[str, Any] = {"分数": scores,
                                     "出分组数": sum(1 for v in scores.values()
                                                     if v is not None),
                                     "档位": {}}
            for line_name, lines in BAND_LINES.items():
                agree = higher = lower = 0
                for g, sc in scores.items():
                    if sc is None:
                        continue
                    band = assign_band(sc, lines)
                    mine = (labels.get(g) or {}).get("band")
                    if not band or not mine:
                        continue
                    if band == mine:
                        agree += 1
                    elif _ORDER.index(band) > _ORDER.index(mine):
                        higher += 1
                    else:
                        lower += 1
                total = agree + higher + lower
                entry["档位"][line_name] = {
                    "可比组数": total, "一致": agree,
                    "一致率": (agree / total) if total else None,
                    "产品更高": higher, "产品更低": lower,
                }
            res[key] = entry

    keys = list(res.keys())
    print("=" * 100)
    print("档位一致率：覆盖度护栏 × s=1 那一桶")
    print("=" * 100)
    print(f"{'组合':<28}{'出分组':>8}", end="")
    for line_name in BAND_LINES:
        print(f"{line_name[:14]:>16}", end="")
    print()
    print("-" * 100)
    for k in keys:
        e = res[k]
        print(f"{k:<28}{e['出分组数']:>8}", end="")
        for line_name in BAND_LINES:
            v = e["档位"][line_name]
            print(f"{str(v['一致']) + '/' + str(v['可比组数']) + ' = ' + format(v['一致率'], '.3f'):>16}",
                  end="")
        print()
    print()
    print("（门槛 1 要求：一致率 ≥ 0.75 且 Spearman ρ ≥ 0.70）")
    print()
    print("=== 「产品更低」的方向计数（系统性偏置的方向）===")
    for k in keys:
        e = res[k]
        parts = []
        for line_name in BAND_LINES:
            v = e["档位"][line_name]
            parts.append(f"{line_name[:8]}: 更高 {v['产品更高']} / 更低 {v['产品更低']}")
        print(f"  {k:<28}{'　'.join(parts)}")

    out = os.path.join(tmp, "aijm_caliber", "档位口径矩阵_20261204.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    print(f"\n已写入 {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
