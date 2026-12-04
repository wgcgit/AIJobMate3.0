"""**s=1 那一桶怎么改 ⇒ 一致率动不动** —— 三个口径的离线对比 ✓ ✓

## 这脚本干什么 ✓ ✓

`exp/score_attribution.py` 量出来的事实 ✓ ✓：

- 已判定项里 **131 条 s=1**，占**已判定权重的 25.5%**，但**贡献 0** ⚠️⚠️
- ⇒ ⇒ 它们**纯拉分** ⇒ ⇒ 全改 s=2 能把平均分抬 **+6.4** ✓ ✓

⇒ ⇒ **这是目前唯一还没试过的、能真正动分数分布的口径** ✓ ✓
⇒ ⇒ 本脚本用**同一条聚合公式**离线重算三个口径 ⇒ ⇒ 比探针快得多 ✓ ✓

| 口径 | 改什么 |
|---|---|
| **c（现状）** | 不改 |
| **k** | **s=1 ⇒ s=2**（命中了但证据旧，别当 0 分） |
| **l** | **s=1 ⇒ 简历未证明**（不进 J ⇒ 既不占分母也不压覆盖度） |

⚠️ **离线重算** ⇒ ⇒ 用的是 `scoring.aggregate` 的**同一条公式** ✓ ✓
⇒ ⇒ **不是新口径，是把两个候选口径喂进同一条公式** ✓ ✓

## 用法 ✓ ✓

```bash
cd backend
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/s1_bucket_experiment.py
```

⚠️ **零模型调用** ✓ ✓。
"""

from __future__ import annotations

import json
import os
import sys
from collections import defaultdict
from typing import Any, Dict, List, Optional, Tuple

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from exp.score_attribution import _level_weight  # noqa: E402

_ORDER = ["不匹配", "一般", "良好", "优秀"]


def assign_band(score: Optional[float],
                lines: Dict[str, float]) -> Optional[str]:
    """按给定的档位线判档 ✓ ✓（`exp/band_prewalk.py` 那个是固定 80/60/40）"""
    if score is None:
        return None
    for name in ("优秀", "良好", "一般"):
        if score >= lines[name]:
            return name
    return "不匹配"

BAND_LINES: Dict[str, Dict[str, float]] = {
    "判定包线 80/60/40": {"优秀": 80.0, "良好": 60.0, "一般": 40.0, "不匹配": 0.0},
    "PRD 分位线 57.65/45.15/33.14": {"优秀": 57.65, "良好": 45.15,
                                   "一般": 33.14, "不匹配": 0.0},
    "回校线 27.22/27.22/0（拟合的）": {"优秀": 27.22, "良好": 27.22,
                                      "一般": 0.0, "不匹配": 0.0},
}

COVERAGE_FLOOR = 0.60


def aggregate_offline(items: List[Dict[str, Any]],
                      mode: str) -> Tuple[Optional[float], float, int]:
    """**同一条聚合公式**（`scoring.aggregate`）的离线实现 ✓ ✓。

    `items` 每项：{w, s, is_gate, gate_state}
    `mode`：`c`（现状）/ `k`（s=1⇒s=2）/ `l`（s=1⇒未证明）
    ⇒ ⇒ 返回 (分数 or None, 覆盖度, 已判定条数)
    """
    total_w = sum(i["w"] for i in items)
    if total_w <= 0:
        return None, 0.0, 0

    judged: List[Dict[str, Any]] = []
    for i in items:
        s = i.get("s")
        if s is None:
            continue                                   # 简历未证明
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
    score = raw if coverage >= COVERAGE_FLOOR else None
    return score, coverage, len(judged)


def main() -> int:
    here = os.path.dirname(os.path.abspath(__file__))
    dump_path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
        os.path.expandvars(r"%TEMP%"), "aijm_caliber",
        "aijm_caliber_reqs_baseline.json")
    manifest_path = sys.argv[2] if len(sys.argv) > 2 else os.path.join(
        here, "samples", "manifest_anchor50.json")
    labels_path = os.path.join(here, "labels", "anchor50_model_side.json")
    probe_path = os.path.join(os.path.dirname(dump_path),
                              "aijm_caliber_probe_baseline.json")

    with open(dump_path, encoding="utf-8") as f:
        rows = json.load(f)
    with open(manifest_path, encoding="utf-8") as f:
        manifest = json.load(f)
    with open(labels_path, encoding="utf-8") as f:
        labels = {x["name"]: x for x in (json.load(f).get("labels") or [])}
    with open(probe_path, encoding="utf-8") as f:
        probe_rows = {r["name"]: r for r in (json.load(f).get("rows") or [])}

    # ---- 权重（**线上同一条链路**）✓ ✓
    from exp.score_attribution import load_group_weights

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
        })

    # ---- 三个口径各重算一遍 ✓ ✓
    res: Dict[str, Dict[str, Any]] = {}
    for mode, label in (("c", "c 现状"), ("k", "k s=1⇒s=2"),
                        ("l", "l s=1⇒简历未证明")):
        scores: Dict[str, Optional[float]] = {}
        for g, items in by_group.items():
            sc, cov, _n = aggregate_offline(items, mode)
            scores[g] = sc
        entry: Dict[str, Any] = {"分数": scores, "出分组数": 0, "档位": {}}
        entry["出分组数"] = sum(1 for v in scores.values() if v is not None)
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
        res[mode] = entry

    # ---- 校验：现状口径算出来的分，要跟探针一致 ✓ ✓
    mism = 0
    for g, sc in res["c"]["分数"].items():
        probe_sc = (probe_rows.get(g) or {}).get("现状分数")
        if probe_sc is None and sc is None:
            continue
        if probe_sc is None or sc is None or abs(probe_sc - sc) > 0.05:
            mism += 1
    print(f"⚠️ **离线重算 vs 探针现状**：不一致 {mism} / {len(by_group)} 组"
          f" ⇒ ⇒ {'✓ 公式对得上' if mism <= 2 else '⚠️ 有偏差，看下面的数'}"
          f"**\n")

    print("=" * 92)
    print("s=1 那一桶：三个口径的对比")
    print("=" * 92)
    print(f"{'指标':<26}{'c 现状':>18}{'k s=1⇒s=2':>18}{'l s=1⇒未证明':>18}")
    print("-" * 92)
    print(f"{'出分组数（覆盖度≥0.60）':<26}"
          f"{res['c']['出分组数']:>18}{res['k']['出分组数']:>18}"
          f"{res['l']['出分组数']:>18}")
    for line_name in BAND_LINES:
        print(f"— 档位线：{line_name}")
        for key in ("可比组数", "一致率", "产品更高", "产品更低"):
            vals = []
            for mode in ("c", "k", "l"):
                v = res[mode]["档位"][line_name][key]
                vals.append(f"{v:.3f}" if isinstance(v, float) else str(v))
            print(f"  {key:<24}{vals[0]:>18}{vals[1]:>18}{vals[2]:>18}")
        print()

    out = os.path.join(os.path.expandvars(r"%TEMP%"), "aijm_caliber",
                       "s1桶实验_20261204.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump({m: {"出分组数": res[m]["出分组数"],
                       "分数": res[m]["分数"],
                       "档位": res[m]["档位"]} for m in res},
                  f, ensure_ascii=False, indent=1)
    print(f"已写入 {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
