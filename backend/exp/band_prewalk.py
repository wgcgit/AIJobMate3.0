"""U1 预走查 —— 把「人标 50 组」里**能机算的那部分先算完** ✓ ✓

## 这脚本干什么 ✓ ✓

门槛 1 要的是「**两个独立标注的人**吵不吵架」⇒ ⇒ **人的那一份必须人来标** ✓ ✗
⇒ ⇒ **但「标」的准备工作全是机械的** ✓ ✓：

1. **产品出不出分** ⇒ 出不了分的组，人**没有信息可标** ⇒ ⇒ 白标 ⇒ ⇒ 必须先说清 ✓ ✓
2. **我的标注（`anchor50_model_side.json`）vs 产品档位**不一致的组
   ⇒ ⇒ **就是最值得人看的那些组** ⇒ ⇒ 人工从「标 50 组」缩到「看 N 组」✓ ✓

⇒ 输出：**一张待确认表**（组名 / 分数 / 产品档位 / 我的档位 / 差几档 / 我的理由）✓ ✓

## 用法 ✓ ✓

```bash
cd backend
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/band_prewalk.py
```

⚠️ **零模型调用** ✓ ✓ —— 分数取自探针的跑批结果（上游走缓存）⇒ 不动基线 ✓ ✓。
"""

from __future__ import annotations

import json
import os
import sys
from typing import Any, Dict, List, Optional

#: 判定包用的档位线（`make_judgement_pack.py` 里那套）✓ ✓
THRESHOLDS = {"优秀": 80.0, "良好": 60.0, "一般": 40.0, "不匹配": 0.0}

#: 档位的顺序 ⇒ 差几档 ✓ ✓
_ORDER = ["不匹配", "一般", "良好", "优秀"]


def assign_band(score: Optional[float]) -> Optional[str]:
    if score is None:
        return None
    for name in ("优秀", "良好", "一般"):
        if score >= THRESHOLDS[name]:
            return name
    return "不匹配"


def main() -> int:
    probe_path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
        os.path.expandvars(r"%TEMP%"), "aijm_caliber", "aijm_caliber_probe.json"
    )
    labels_path = sys.argv[2] if len(sys.argv) > 2 else os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        "labels", "anchor50_model_side.json",
    )

    with open(probe_path, encoding="utf-8") as f:
        probe = json.load(f)
    with open(labels_path, encoding="utf-8") as f:
        lab_doc = json.load(f)
    labels = {x["name"]: x for x in lab_doc.get("labels") or []}

    rows: List[Dict[str, Any]] = []
    no_score: List[Dict[str, Any]] = []
    mismatch: List[Dict[str, Any]] = []

    for r in probe.get("rows") or []:
        name = r.get("name")
        score = r.get("现状分数")
        band = assign_band(score)
        mine = (labels.get(name) or {}).get("band")
        row = {
            "组": name,
            "分数": score,
            "产品档位": band,
            "我的档位": mine,
            "差档数": (abs(_ORDER.index(band) - _ORDER.index(mine))
                       if band and mine else None),
            "我标时看过分数": (labels.get(name) or {}).get("seen_score"),
            "置信度": (labels.get(name) or {}).get("confidence"),
            "我的理由": (labels.get(name) or {}).get("why"),
        }
        rows.append(row)
        if band is None:
            no_score.append(row)
        elif mine and band != mine:
            mismatch.append(row)

    mismatch.sort(key=lambda x: (-(x["差档数"] or 0), -(x["分数"] or 0)))

    print(f"锚定集 {len(rows)} 组　模型侧标注 {len(labels)} 条")
    print()
    print(f"=== 一、产品**出不了分**的组：{len(no_score)} 组 ===")
    print("⇒ ⚠️ **这些组人没有信息可标** ⇒ ⇒ U1 标之前得先定口径"
          "（要么跳过、要么按「证据已证明的部分」判）⇒ **这是 U1 最大的坑** ⚠️ ⚠️")
    for r in no_score[:40]:
        print(f"  {r['组']}　我的档位「{r['我的档位']}」"
              f"（置信度 {r['置信度']}）")
    print()
    print(f"=== 二、我的标注 vs 产品档位**不一致**：{len(mismatch)} 组 ===")
    print("⇒ ⇒ **这就是最值得人看的那些组** ⇒ ⇒ 人工从「标 50 组」缩到「看这 N 组」✓ ✓")
    for r in mismatch:
        print(f"  {r['组']}　分数 {r['分数']:.2f}　"
              f"产品「{r['产品档位']}」vs 我的「{r['我的档位']}」"
              f"（差 {r['差档数']} 档｜我标时看过分数：{r['我标时看过分数']}）")
        print(f"      我的理由：{r['我的理由']}")

    agree = len(rows) - len(no_score) - len(mismatch)
    print()
    print(f"=== 小结 ===")
    print(f"  出分且一致 {agree} 组　出分但不一致 {len(mismatch)} 组　"
          f"出不了分 {len(no_score)} 组")

    out = os.path.join(os.path.dirname(labels_path), "档位预走查_20261204.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump({"全部": rows, "出不了分": no_score, "不一致": mismatch},
                  f, ensure_ascii=False, indent=1)
    print(f"  已写入 {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
