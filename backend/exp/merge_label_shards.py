# -*- coding: utf-8 -*-
"""把**分片标注**合成一份通道正本（只读）✓✓

## 为什么要有这个 ✓✓

盲标通道是**分片并行**做的（每片 9 组）⇒ 落盘是 9 个小 JSON ⇒
评测脚本要的是**一份整表** ⇒ ⇒ 本脚本只做「拼接 + 校验」，**不做任何裁决** ✓✓

* **只读**：不写库、不改产品代码、不改判据 ✓✓
* **校验**（任一不过 ⇒ 硬停）：组名唯一 / 档位合法 / 组数齐 / 无空档位 ✓✓
* ⚠️ **不合并两个通道** ⇒ 两个通道的合并与相邻档裁决走
  `exp/merge_holdout_labels.py`（与 50 组那轮**同一套机制**）✓✓

## 用法 ✓✓

```bash
cd backend
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/merge_label_shards.py \
  --shards "exp/labels/inbox/holdout81_r1_*.json" \
  --out exp/labels/holdout81_blind_r1.json \
  --expect 81
```
"""

from __future__ import annotations

import argparse
import glob
import io
import json
import os
from typing import Any, Dict, List

BANDS = ("优秀", "良好", "一般", "不匹配")
LEVEL = {"优秀": 3, "良好": 2, "一般": 1, "不匹配": 0}


def collect(pattern: str) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for path in sorted(glob.glob(pattern)):
        data = json.load(io.open(path, encoding="utf-8"))
        labels = data.get("labels")
        if not isinstance(labels, list):
            raise SystemExit(f"!! {path} 里没有 labels 数组 ⇒ 停下")
        for r in labels:
            rows.append({"name": r.get("name"), "band": r.get("band"),
                         "confidence": r.get("confidence") or r.get("level_str")
                         or r.get("把握"),
                         "seen_score": bool(r.get("seen_score", False)),
                         "why": r.get("why") or "",
                         "_src": os.path.basename(path)})
    return rows


def validate(rows: List[Dict[str, Any]], expect: int) -> None:
    names = [r["name"] for r in rows]
    dup = {n for n in names if names.count(n) > 1}
    if dup:
        raise SystemExit(f"!! 组名重复：{sorted(dup)[:10]} ⇒ 停下")
    bad = [f"{r['name']}({r['band']!r})" for r in rows if r["band"] not in BANDS]
    if bad:
        raise SystemExit(f"!! 档位非法：{bad[:10]} ⇒ 停下")
    if expect and len(rows) != expect:
        raise SystemExit(f"!! 组数 {len(rows)} ≠ 期望 {expect} ⇒ 停下")
    miss = [r["name"] for r in rows if not r.get("name")]
    if miss:
        raise SystemExit(f"!! 有 {len(miss)} 行没有组名 ⇒ 停下")


def main() -> int:
    ap = argparse.ArgumentParser(description="分片标注 → 通道正本（拼接 + 校验）")
    ap.add_argument("--shards", required=True, help="分片 glob")
    ap.add_argument("--out", required=True)
    ap.add_argument("--expect", type=int, default=81)
    ap.add_argument("--channel", default="", help="通道名（写进产物的说明）")
    args = ap.parse_args()

    paths = sorted(glob.glob(args.shards))
    if not paths:
        print(f"!! 没匹配到分片：{args.shards}")
        return 2
    rows = collect(args.shards)
    validate(rows, args.expect)

    out_rows = []
    for r in sorted(rows, key=lambda x: x["name"]):
        out_rows.append({
            "name": r["name"],
            "band": r["band"],
            "level": LEVEL[r["band"]],
            "confidence": r["confidence"] or "medium",
            "seen_score": r["seen_score"],
            "why": r["why"],
        })
    payload = {
        "说明": f"留出集 · {args.channel or '盲标通道'} · 分片合并（{len(paths)} 片 / {len(out_rows)} 组）",
        "标注者": "模型盲标通道（Claude Opus 4.8 · blind）",
        "标注来源": [os.path.basename(p) for p in paths],
        "盲法说明": "只读 JD 与简历原文；未看产品分数/覆盖度/档位/判定包；未看其它组标注",
        "labels": out_rows,
    }
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with io.open(args.out, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=1)
    dist = {b: sum(1 for r in out_rows if r["band"] == b) for b in BANDS}
    print(f"✅ {len(out_rows)} 组 → {args.out}   档位分布 {dist}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
