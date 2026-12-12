"""**双通道标注对比** —— Claude 第二通道盲标 vs 第一通道（模型侧）✓ ✓

## 这脚本干什么 ✓ ✓

U1（标 50 组档位）由主理人 **2026-12-12 委派给 Claude** ✓ ✓。
Claude 按**盲标协议**重标了一遍（第二通道：只读 JD 与简历原文，不看产品分数、
不看判定包、不看第一通道标注）⇒ ⇒ 产出
`exp/labels/anchor50_claude_blind_20261212.json` ✓ ✓

本脚本对比两个通道：

| 对比 | 含义 |
|---|---|
| **A vs B**（档位直接比） | **自一致性**：同一个标注人、两遍独立盲标的吻合度 ⇒ ⇒ 测「标注协议稳不稳」 |
| **产品 vs B**（矩阵分 × 档位线） | 产品分数 vs 第二通道（需要探针跑批产物，见下） |

⚠️⚠️ **必须如实说** ✓ ✓：两份标注**同源**（都是 Claude）⇒ ⇒
**A vs B 的一致率是自一致性，不是门槛 1 要求的「双人独立标注一致率」** ✓ ✗
⇒ ⇒ 门槛 1 按 PRD 字面**仍未满足**（缺人类那一份）⇒ ⇒ **这个数不能拿去开档位开关** ⚠️⚠️

## 用法 ✓ ✓

```bash
cd backend
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/claude_dual_channel.py
# 可选：带上探针跑批产物再算「产品 vs 第二通道」
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/claude_dual_channel.py "%TEMP%/aijm_caliber/aijm_caliber_probe.json"
```

⚠️ **对比本身零模型调用** ✓ ✓；「产品 vs B」那一半依赖探针产物（探针也要连库）✓ ✓
"""

from __future__ import annotations

import json
import math
import os
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

HERE = Path(__file__).parent
ORDER = ["不匹配", "一般", "良好", "优秀"]

BAND_LINES: Dict[str, Dict[str, float]] = {
    "判定包线 80/60/40": {"优秀": 80.0, "良好": 60.0, "一般": 40.0},
    "PRD 分位线 57.65/45.15/33.14": {"优秀": 57.65, "良好": 45.15, "一般": 33.14},
    "回校线 27.22/27.22/0": {"优秀": 27.22, "良好": 27.22, "一般": 0.0},
}


def _labels(path: Path) -> Dict[str, Dict[str, Any]]:
    with open(path, encoding="utf-8") as f:
        return {x["name"]: x for x in (json.load(f).get("labels") or [])}


def assign_band(score: Optional[float], lines: Dict[str, float]) -> Optional[str]:
    if score is None:
        return None
    for nm in ("优秀", "良好", "一般"):
        if score >= lines[nm]:
            return nm
    return "不匹配"


def product_score(row: Dict[str, Any], variant: str) -> Optional[float]:
    """从探针行取矩阵分 ✓ ✓：h = B1 开（新基线）；c = 现状对照 ✓ ✓。"""
    if variant == "c":
        return row.get("现状矩阵分")
    return ((row.get("各选项") or {}).get(variant) or {}).get("矩阵分")


def main() -> int:
    a_path = HERE / "labels" / "anchor50_model_side.json"
    b_path = HERE / "labels" / "anchor50_claude_blind_20261212.json"
    A, B = _labels(a_path), _labels(b_path)
    names = sorted(set(A) & set(B))

    agree = 0
    diffs: List[Tuple[str, str, str]] = []
    for n in names:
        ba, bb = A[n]["band"], B[n]["band"]
        if ba == bb:
            agree += 1
        else:
            diffs.append((n, ba, bb))
    print("=" * 76)
    print("双通道标注对比（A=模型侧第一通道 ｜ B=Claude 第二通道盲标）")
    print("=" * 76)
    print(f"可比 {len(names)} 组　一致 {agree} ⇒ **自一致性 {agree / len(names):.3f}**")
    print("A 分布:", dict(Counter(A[n]["band"] for n in names)))
    print("B 分布:", dict(Counter(B[n]["band"] for n in names)))
    hi = sum(1 for _, ba, bb in diffs if ORDER.index(bb) > ORDER.index(ba))
    print(f"不一致 {len(diffs)} 组（第二通道更高 {hi} / 更低 {len(diffs) - hi}）：")
    for n, ba, bb in diffs:
        print(f"  {n}　A={ba} / B={bb}")

    xs = [A[n]["level"] for n in names]
    ys = [B[n]["level"] for n in names]
    m = len(xs)
    mx, my = sum(xs) / m, sum(ys) / m
    cov = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    vx = sum((x - mx) ** 2 for x in xs)
    vy = sum((y - my) ** 2 for y in ys)
    rho = cov / math.sqrt(vx * vy) if vx and vy else float("nan")
    print(f"Spearman ρ（level）= {rho:.3f}")

    print()
    print("⚠️ 出处更正（2026-12-12 主理人指出）：两通道上游分别是 MiniMax-2.7 与 GLM-5.3-Flash"
          "（文件自报模型名来自 harness 注入不可信）⇒ 这是**跨模型一致率**，不是自证；"
          "但两通道口径与协议同源、且都不是人 ⇒ 仍不能当门槛 1 的「双人独立标注」用 ✓ ✗")

    probe_path = sys.argv[1] if len(sys.argv) > 1 else ""
    if probe_path and os.path.exists(probe_path):
        with open(probe_path, encoding="utf-8") as f:
            rows = {r["name"]: r for r in (json.load(f).get("rows") or [])}
        for variant, vname in (("h", "B1 开（新基线）"), ("c", "现状（对照）")):
            print()
            print(f"=== 产品矩阵分（50 组）vs 第二通道盲标 ｜ {vname} ===")
            for ln, lines in BAND_LINES.items():
                ag = up = dn = 0
                for n, b in B.items():
                    pb = assign_band(product_score(rows.get(n) or {}, variant), lines)
                    if pb is None:
                        continue
                    if pb == b["band"]:
                        ag += 1
                    elif ORDER.index(pb) > ORDER.index(b["band"]):
                        up += 1
                    else:
                        dn += 1
                tot = ag + up + dn
                print(f"  {ln}: {ag}/{tot} = {ag / tot:.3f}　(产品更高 {up} / 更低 {dn})")
    elif probe_path:
        print(f"\n（给了 --probe 路径但文件不存在 ⇒ 跳过「产品 vs B」：{probe_path}）")
    else:
        print("\n（没给探针跑批产物 ⇒ 只算 A vs B；要算「产品 vs B」请把"
              " exp/caliber_probe.py 的产物路径当第 1 个参数传进来）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
