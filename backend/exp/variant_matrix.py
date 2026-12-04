"""**每个口径 × 每个呈现方式的一致率** —— 用探针的权威数据算 ✓ ✓

## 这脚本干什么 ✓ ✓

前面的矩阵（`exp/band_caliber_matrix.py`）是**离线重算**，与探针逐位对比还差 6/50 组
⇒ ⇒ **这个脚本直接读探针的跑批结果** ⇒ ⇒ **数字就是线上那一套算出来的** ✓ ✓

两个维度：

| 维度 | 取哪列 |
|---|---|
| **呈现方式** | **对外分**（带覆盖度护栏）/ **矩阵分**（摘掉护栏） |
| **口径** | c 现状 / h 学历时效 / g 原子化 / b 派生短语 / … 每个变体都算一遍 |

⇒ ⇒ **哪个组合能把一致率推过 0.75** ⇒ ⇒ **一目了然** ✓ ✓

## 用法 ✓ ✓

```bash
cd backend
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/variant_matrix.py
```

⚠️ **零模型调用** ✓ ✓。
"""

from __future__ import annotations

import json
import os
import sys
from typing import Any, Dict, List, Optional

_ORDER = ["不匹配", "一般", "良好", "优秀"]

BAND_LINES: Dict[str, Dict[str, float]] = {
    "判定包线 80/60/40": {"优秀": 80.0, "良好": 60.0, "一般": 40.0, "不匹配": 0.0},
    "PRD 分位线 57.65/45.15/33.14": {"优秀": 57.65, "良好": 45.15,
                                   "一般": 33.14, "不匹配": 0.0},
    "回校线 27.22/27.22/0（拟合的）": {"优秀": 27.22, "良好": 27.22,
                                      "一般": 0.0, "不匹配": 0.0},
}

VARIANT_NAMES = {
    "c": "c 现状",
    "a": "a 挂不上的也用词表细项",
    "b": "b 挂上的改用派生短语",
    "d": "d 判定式改",
    "e": "e 锚定表改",
    "f": "f 权重改",
    "g": "g 信号原子化",
    "h": "h 学历不适用时效",
}


def assign_band(score: Optional[float],
                lines: Dict[str, float]) -> Optional[str]:
    if score is None:
        return None
    for name in ("优秀", "良好", "一般"):
        if score >= lines[name]:
            return name
    return "不匹配"


def score_of(row: Dict[str, Any], variant: str,
             raw: bool) -> Optional[float]:
    """取一组的分数 ✓ ✓。

    `raw=False` ⇒ 对外分（带覆盖度护栏）；`raw=True` ⇒ 矩阵分 ✓ ✓
    """
    if variant == "c":
        return row.get("现状矩阵分") if raw else row.get("现状分数")
    opts = row.get("各选项") or {}
    v = opts.get(variant) or {}
    return v.get("矩阵分") if raw else v.get("分数")


def evaluate(rows: List[Dict[str, Any]],
             labels: Dict[str, Any],
             variant: str,
             raw: bool) -> Dict[str, Any]:
    out: Dict[str, Any] = {"出分组数": 0, "档位": {}}
    for line_name, lines in BAND_LINES.items():
        agree = higher = lower = 0
        n = 0
        for r in rows:
            sc = score_of(r, variant, raw)
            if sc is None:
                continue
            n += 1
            band = assign_band(sc, lines)
            mine = (labels.get(r.get("name")) or {}).get("band")
            if not band or not mine:
                continue
            if band == mine:
                agree += 1
            elif _ORDER.index(band) > _ORDER.index(mine):
                higher += 1
            else:
                lower += 1
        total = agree + higher + lower
        out["档位"][line_name] = {
            "可比组数": total, "一致": agree,
            "一致率": (agree / total) if total else None,
            "产品更高": higher, "产品更低": lower,
        }
    out["出分组数"] = sum(1 for r in rows
                          if score_of(r, variant, raw) is not None)
    return out


def main() -> int:
    here = os.path.dirname(os.path.abspath(__file__))
    tmp = os.path.expandvars(r"%TEMP%")
    probe_path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
        tmp, "aijm_caliber", "aijm_caliber_probe.json")
    labels_path = os.path.join(here, "labels", "anchor50_model_side.json")

    with open(probe_path, encoding="utf-8") as f:
        rows = (json.load(f).get("rows") or [])
    with open(labels_path, encoding="utf-8") as f:
        labels = {x["name"]: x for x in (json.load(f).get("labels") or [])}

    variants = [v for v in ("c", "a", "b", "d", "e", "f", "g", "h")
                if any(score_of(r, v, False) is not None
                       or score_of(r, v, True) is not None for r in rows)]

    res: Dict[str, Dict[str, Any]] = {}
    for raw, raw_name in ((False, "对外分（带护栏）"), (True, "矩阵分（无护栏）")):
        for v in variants:
            res[f"{raw_name} / {VARIANT_NAMES.get(v, v)}"] = evaluate(
                rows, labels, v, raw)

    print("=" * 118)
    print("一致率：呈现方式 × 口径（门槛 1 要求 ≥0.75 且 ρ ≥0.70）")
    print("=" * 118)
    print(f"{'组合':<40}{'出分组':>8}"
          f"{'判定包线':>16}{'PRD 分位线':>16}{'回校线':>16}")
    print("-" * 118)
    for k, e in res.items():
        cells = []
        for line_name in BAND_LINES:
            v = e["档位"][line_name]
            cells.append(f"{v['一致']}/{v['可比组数']}={v['一致率']:.3f}")
        print(f"{k:<40}{e['出分组数']:>8}{cells[0]:>16}{cells[1]:>16}{cells[2]:>16}")
    print()

    print("=== 「产品更低」的方向计数（系统性偏置）===")
    for k, e in res.items():
        parts = []
        for line_name in BAND_LINES:
            v = e["档位"][line_name]
            parts.append(f"{line_name[:6]}: 更高{v['产品更高']}/更低{v['产品更低']}")
        print(f"  {k:<40}{'　'.join(parts)}")

    out = os.path.join(tmp, "aijm_caliber", "口径变体矩阵_20261204.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    print(f"\n已写入 {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
