# -*- coding: utf-8 -*-
"""留出集 · **多通道标签比对**（只读）✓✓

## 它回答什么 ✓✓

留出集现在有**三条独立标签通道** ✓✓：

| 通道 | 文件 | 性质 |
|---|---|---|
| 代理通道 | `exp/labels/holdout81_llmproxy.json` | ChatGPT + 豆包（模型代理）✓✓ |
| 盲标 R1 | `exp/labels/holdout81_blind_r1.json` | 本项目模型盲标（第 1 轮）✓✓ |
| 盲标 R2 | `exp/labels/holdout81_blind_r2.json` | 本项目模型盲标（第 2 轮，独立）✓✓ |

⇒ ⇒ **一个关键问题**：产品那 0.357 的层 A 一致率，到底是**产品真错**，还是**代理标签噪声**？✓✓
⇒ ⇒ 本脚本给出**三通道两两一致率 + 逐组三列对照 + 分歧组清单** ✓✓

## ⚠️ 口径纪律 ✓✓

* **只读**：不改任何标签、不改判据、不裁决 ✓✓
* **一致率按「档位完全相同」算**（相邻档算不一致 ⇒ 与 `holdout_eval` 口径一致）✓✓
* **不产结论**：只给数 ⇒ 结论由人（主理人/我）在文档里写 ✓✓

## 用法 ✓✓

```bash
cd backend
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/holdout_channel_compare.py \
  --channels proxy=exp/labels/holdout81_llmproxy.json \
              r1=exp/labels/holdout81_blind_r1.json \
              r2=exp/labels/holdout81_blind_r2.json \
  --freeze-file exp/holdout/holdout81_product_scores_final.json \
  --out exp/holdout/holdout81_channel_compare.json
```
"""

from __future__ import annotations

import argparse
import io
import json
import os
import sys
from itertools import combinations
from typing import Any, Dict, List

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, BACKEND)

import holdout_eval as H  # noqa: E402

BANDS = ("优秀", "良好", "一般", "不匹配")
LEVEL = {"优秀": 3, "良好": 2, "一般": 1, "不匹配": 0}


def _load(path: str) -> Dict[str, Dict[str, Any]]:
    data = json.load(io.open(path, encoding="utf-8"))
    rows = data.get("labels") or []
    return {r["name"]: r for r in rows}


def _agree(a: Dict[str, Dict], b: Dict[str, Dict],
           names: List[str]) -> Dict[str, Any]:
    same = sum(1 for n in names if a[n]["band"] == b[n]["band"])
    near = sum(1 for n in names
               if a[n]["band"] != b[n]["band"]
               and abs(LEVEL[a[n]["band"]] - LEVEL[b[n]["band"]]) == 1)
    return {"一致组数": same, "一致率": round(same / len(names), 4) if names else None,
            "相邻档分歧组数": near,
            "分歧档数≥2": len(names) - same - near}


def main() -> int:
    ap = argparse.ArgumentParser(description="留出集 · 多通道标签比对（只读）")
    ap.add_argument("--channels", nargs="+", required=True,
                    help="每项形如 名称=路径")
    ap.add_argument("--freeze-file", default=os.path.join(
        HERE, "holdout", "holdout81_product_scores_final.json"))
    ap.add_argument("--out", default=os.path.join(
        HERE, "holdout", "holdout81_channel_compare.json"))
    args = ap.parse_args()

    chans: Dict[str, Dict[str, Dict]] = {}
    for spec in args.channels:
        name, _, path = spec.partition("=")
        if not path:
            print(f"!! 通道格式不对：{spec} ⇒ 形如 名称=路径")
            return 2
        if not os.path.exists(path):
            print(f"!! 找不到通道文件：{path}")
            return 2
        chans[name] = _load(path)

    frozen = json.load(io.open(args.freeze_file, encoding="utf-8"))
    prod = {r["name"]: r for r in frozen["产品侧"]}
    names = sorted(set(prod) & set.intersection(*[set(v) for v in chans.values()]))
    print(f"共同覆盖 {len(names)} 组（产品侧 {len(prod)} 组）✓✓")

    # 两两一致率 ✓✓
    pairs = {}
    for a, b in combinations(chans, 2):
        pairs[f"{a}↔{b}"] = _agree(chans[a], chans[b], names)

    # 各通道 vs 产品侧（档位一致率）✓✓
    vs_prod = {}
    for c, data in chans.items():
        same = sum(1 for n in names
                   if data[n]["band"] == prod[n].get("定稿档(定稿线)"))
        vs_prod[c] = {"与产品档位一致组数": same,
                      "一致率": round(same / len(names), 4) if names else None}

    # 三通道全同 / 两两分歧 ✓✓
    rows = []
    for n in names:
        bands = {c: chans[c][n]["band"] for c in chans}
        prod_band = prod[n].get("定稿档(定稿线)")
        rows.append({
            "组": n, "层": prod[n].get("层"), "产品档": prod_band,
            **{f"{c}档": v for c, v in bands.items()},
            "三通道一致": len(set(bands.values())) == 1,
            "产品落在三通道众数内": prod_band in
            sorted(set(bands.values()),
                   key=lambda b: -sum(1 for v in bands.values() if v == b)),
        })
    all_same = [r for r in rows if r["三通道一致"]]
    three_way = [r for r in rows if not r["三通道一致"]]

    out = {
        "说明": "留出集 · 多通道标签比对（只读）",
        "⚠️性质": "三通道都是**模型标签**（代理 + 本项目盲标双轮）⇒ "
                  "**不是人工口径** ⇒ 对外承诺仍需真人标注 ✓✓",
        "组数": len(names),
        "两两一致率": pairs,
        "各通道与产品档位一致率": vs_prod,
        "三通道全同组数": len(all_same),
        "三通道有分歧组数": len(three_way),
        "逐组": rows,
    }
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with io.open(args.out, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)

    print("\n== 两两一致率 ==")
    for k, v in pairs.items():
        print(f"  {k:<18} 一致 {v['一致组数']:>3}/{len(names)} = {v['一致率']}"
              f"  相邻档分歧 {v['相邻档分歧组数']:>3}  差≥2档 {v['分歧档数≥2']:>3}")
    print("\n== 各通道 vs 产品档位 ==")
    for k, v in vs_prod.items():
        print(f"  {k:<8} {v['与产品档位一致组数']:>3}/{len(names)} = {v['一致率']}")
    print(f"\n三通道全同 {len(all_same)} 组 / 有分歧 {len(three_way)} 组")
    print("\n== 分歧组（三通道各一列 + 产品档）==")
    print(f"  {'组':<10}{'层':<8}{'产品':<8}" + "".join(f"{c:<8}" for c in chans))
    for r in three_way:
        print(f"  {r['组']:<10}{str(r['层']):<8}{str(r['产品档']):<8}"
              + "".join(f"{str(r[f'{c}档']):<8}" for c in chans))
    print(f"\n落盘：{args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
