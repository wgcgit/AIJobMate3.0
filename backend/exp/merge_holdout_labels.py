#!/usr/bin/env python
"""合并两份留出集盲标（R1/R2）为留出集正本人工标注。

规则（与 `exp/merge_human_labels.py` 同款，主理人可逐行推翻后重跑）：
  1. **共识行**（两份 band 相同）：档位取共识；把握取两份中较高（独立一致 ⇒ 更有信心）；
     理由取 R1 原文；`seen_score` = 双方 OR。
  2. **分歧行**：按 JD 原文证据裁决。裁决值写在
     `exp/labels/holdout60_adjudications.json`（`{组名: {"band": ..., "why": ...}}`），
     **没写裁决的分歧行 ⇒ 直接 FAIL 并列出，不产出正本**（不许悄悄跳过）。

输出：
  - `docs/V3.2-留出集-标注结果-合并.md`（两栏并排的共识/分歧裁决表）
  - `exp/labels/holdout60_human.json`（正本 JSON，供复核脚本读）

用法：
  cd backend
  PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/merge_holdout_labels.py
"""

from __future__ import annotations

import io
import json
import os
import sys
from typing import Any, Dict, List

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))      # backend/exp → 仓库根
DOCS = os.path.join(ROOT, "docs")
LABELS = os.path.join(HERE, "labels")

R1 = os.path.join(LABELS, "holdout60_human_r1.json")
R2 = os.path.join(LABELS, "holdout60_human_r2.json")
ADJ = os.path.join(LABELS, "holdout60_adjudications.json")
OUT_JSON = os.path.join(LABELS, "holdout60_human.json")
OUT_MD = os.path.join(DOCS, "V3.2-留出集-标注结果-合并.md")

BAND_LEVEL = {"优秀": 3, "良好": 2, "一般": 1, "不匹配": 0}
CONF_RANK = {"low": 0, "medium": 1, "high": 2}


def _load(path: str) -> Dict[str, Any]:
    with io.open(path, encoding="utf-8") as fh:
        return json.load(fh)


def main() -> int:
    for p in (R1, R2):
        if not os.path.exists(p):
            print(f"FAIL: 缺标注文件 {p}")
            return 2
    r1, r2 = _load(R1), _load(R2)
    l1 = {l["name"]: l for l in r1["labels"]}
    l2 = {l["name"]: l for l in r2["labels"]}
    names = [l["name"] for l in r1["labels"]]

    missing2 = [n for n in names if n not in l2]
    if missing2:
        print(f"FAIL: R2 缺 {len(missing2)} 组：{missing2[:5]}")
        return 2
    missing1 = [n for n in l2 if n not in l1]
    if missing1:
        print(f"FAIL: R1 缺 {len(missing1)} 组：{missing1[:5]}")
        return 2

    adjudications: Dict[str, Dict[str, str]] = {}
    if os.path.exists(ADJ):
        adjudications = _load(ADJ)

    merged: List[Dict[str, Any]] = []
    disputes: List[Dict[str, Any]] = []
    consensus: List[str] = []
    for name in names:
        a, b = l1[name], l2[name]
        seen = bool(a.get("seen_score")) or bool(b.get("seen_score"))
        if a["band"] == b["band"]:
            conf = max((a.get("confidence", "medium"), b.get("confidence", "medium")),
                       key=lambda c: CONF_RANK.get(c, 1))
            merged.append({"name": name, "band": a["band"],
                           "level": BAND_LEVEL[a["band"]], "confidence": conf,
                           "seen_score": seen, "why": a.get("why", "")})
            consensus.append(name)
        else:
            adj = adjudications.get(name)
            if adj is None:
                disputes.append({"name": name, "r1": a["band"], "r2": b["band"]})
                continue
            merged.append({"name": name, "band": adj["band"],
                           "level": BAND_LEVEL[adj["band"]], "confidence": "high",
                           "seen_score": seen, "why": adj.get("why", "")})

    if disputes:
        print(f"FAIL: {len(disputes)} 条分歧行还没有裁决"
              f"（写进 {ADJ} 后重跑）⇒ **不产出正本** ✓")
        for d in disputes:
            print(f"  {d['name']}: R1={d['r1']} R2={d['r2']}")
        return 2

    doc = {
        "说明": "留出集正本人工标注 = 两份独立盲标（R1/R2）合并："
                f"{len(consensus)} 条共识 + {len(merged) - len(consensus)} 条分歧按 JD 原文证据裁决"
                "（裁决条目见 exp/labels/holdout60_adjudications.json，主理人可逐行推翻后重跑本脚本）。",
        "标注者": "主理人（双人盲标 R1/R2 合并 + 分歧行 JD 证据裁决）",
        "标注来源": ["holdout60_human_r1.json", "holdout60_human_r2.json"],
        "labels": merged,
    }
    with io.open(OUT_JSON, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=1)
        fh.write("\n")

    L = ["# 留出集 · 人工标注结果（合并版 · 两栏并排）", "",
         "> 合并规则：两份独立盲标**档位相同**的组直接合并（把握取较高、理由取 R1、"
         "`seen_score` 取双方 OR）；**档位不同**的组按 **JD 原文证据**裁决，"
         "理由列前缀 `【裁决】`（裁决条目见 `exp/labels/holdout60_adjudications.json`，",
         "> 主理人可逐行推翻，改完重跑 `exp/merge_holdout_labels.py` 即可再生成）。", "",
         "| 组名 | A 档位 | B 档位 | 档位 | 把握 | 见过产品分 | 一句话理由 |",
         "|---|---|---|---|---|---|---|"]
    for m in merged:
        a, b = l1[m["name"]], l2[m["name"]]
        src = "共识" if m["name"] in consensus else "裁决"
        L.append(f"| {m['name']} | {a['band']} | {b['band']} | {m['band']} | "
                 f"{m['confidence']} | {'true' if m['seen_score'] else 'false'} | "
                 f"【{src}】{m['why']} |")
    L += ["", "## 裁决记录（只列分歧组）", "",
          "| 组名 | A 档位 | B 档位 | 裁决档位 | 裁决依据 |", "|---|---|---|---|---|"]
    for m in merged:
        if m["name"] in consensus:
            continue
        a, b = l1[m["name"]], l2[m["name"]]
        L.append(f"| {m['name']} | {a['band']} | {b['band']} | {m['band']} | {m['why']} |")
    with io.open(OUT_MD, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(L) + "\n")

    print(f"consensus={len(consensus)} adjudicated={len(merged) - len(consensus)}")
    print(f"wrote {OUT_MD}")
    print(f"wrote {OUT_JSON}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
