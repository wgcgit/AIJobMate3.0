# -*- coding: utf-8 -*-
"""留出集盲标**答案纸**生成器 —— 产出两份空白答案纸 ✓✓

产出（与「门槛 1 · 50 组」那轮的**结果文件**同规格 ✓✓）：

1. `docs/V3.2-留出集-标注结果1.md` —— **标注员 A** 的答案纸
2. `docs/V3.2-留出集-标注结果2.md` —— **标注员 B** 的答案纸

每份 = **81 行表格**（组名 / 档位 / 把握 / 见过产品分 / 一句话理由）+ **末尾盲标声明** ✓✓

⚠️ **为什么是两份独立文件而不是一个带 §1/§2 的模板** ✓✓ ——
50 组那轮就是**两份独立结果文件**（`门槛1-标注结果1.md` / `结果2.md`）⇒ 沿用同一规格 ✓✓
⇒ 两位标注员**各拿一份** ⇒ **互不可见对方的答案**（双人独立盲标的前提）✓✓
⇒ 合并脚本认这种**裸表**（没有 § 小节标题也没问题）✓✓

## 用法 ✓✓

```bash
cd backend
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/make_holdout_answers.py \
  --manifest exp/samples/manifest_holdout81.json \
  --out1 ../docs/V3.2-留出集-标注结果1.md \
  --out2 ../docs/V3.2-留出集-标注结果2.md
```
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any, Dict, List

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
ROOT = os.path.dirname(BACKEND)

BANDS = "优秀 / 良好 / 一般 / 不匹配"
CONFS = "high / medium / low"


def _read(path: str) -> str:
    with open(path, encoding="utf-8") as fh:
        return fh.read().replace("\r\n", "\n")


def build_sheet(manifest: Dict[str, Any], who: str) -> str:
    """一份答案纸 ✓✓ —— 头部说明 + 81 行表 + 盲标声明 ✓✓"""
    inputs = manifest["inputs"]
    N = len(inputs)
    L: List[str] = []
    A = L.append
    A(f"# 留出集 · 人工标注结果（文件{who}）")
    A("")
    A(f"> 标注员 {who} 的答案纸 · **{N} 组** · 组名 `留出_01` … `留出_{N:02d}`")
    A(">")
    A("> **怎么填**（每组一行，从上往下）：")
    A(">")
    A("> | 列 | 填什么 |")
    A("> |---|---|")
    A(f"> | 组名 | **不要改**（要一字不差） |")
    A(f"> | 档位 | {BANDS} 四选一 |")
    A(f"> | 把握 | {CONFS}（拿不准就 medium / low） |")
    A("> | 见过产品分 | 见过产品对这组的分数/档位/判定就填 `true`，否则 `false`（**正常全 false**） |")
    A("> | 一句话理由 | 写给未来的自己看：为什么是这一档（不用长） |")
    A(">")
    A("> ⚠️ **盲标红线**：标注期间不要看产品对这 81 组的任何分数/档位/判定，")
    A("> 也不要打开 `backend/exp/labels/` 下任何既有标注文件当参考。")
    A("> ⚠️ **全部 81 组都要标**（明显不合适的就填「不匹配」——「没标」不是保守）。")
    A(">")
    A("> 📌 **交回方式**：把这个文件填完发回即可（表格直接填就行）。")
    A("> 不想填表格也可以：用 `backend/exp/label_tool/holdout81.html` 标完导出 JSON，一样收 ✓✓")
    A("")
    A("---")
    A("")
    A(f"## 标注结果（{N} 组）")
    A("")
    A("| 组名 | 档位 | 把握 | 见过产品分 | 一句话理由 |")
    A("|---|---|---|---|---|")
    for it in inputs:
        A(f"| {it['name']} |  |  |  |  |")
    A("")
    A("---")
    A("")
    A("## 盲标声明（交回时请一并保留并填写）")
    A("")
    A("```text")
    A("盲标声明")
    A(f"- 标注人：____________（标注员 {who}）")
    A("- 标注日期：____________")
    A(f"- 我确认：标注期间我没有查看本产品对这 {N} 组的分数、档位或判定；")
    A("  若从任何渠道看过，我已在上面逐组标记「见过产品分 = true」。")
    A("- 我确认：我没有打开 backend/exp/labels/ 下任何既有标注文件作为参考。")
    A("- 我确认：我没有与另一位标注员交流过本批组的判断。")
    A(f"- 我确认：{N} 组全部标完，每组一档，没有反复横跳。")
    A("```")
    A("")
    return "\n".join(L) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description="留出集盲标答案纸生成器")
    ap.add_argument("--manifest", default=os.path.join(
        BACKEND, "exp", "samples", "manifest_holdout81.json"))
    ap.add_argument("--out1", default=os.path.join(
        ROOT, "docs", "V3.2-留出集-标注结果1.md"))
    ap.add_argument("--out2", default=os.path.join(
        ROOT, "docs", "V3.2-留出集-标注结果2.md"))
    args = ap.parse_args()

    manifest = json.loads(_read(args.manifest))
    n = len(manifest["inputs"])
    for path, who in ((args.out1, "1（标注员 A）"), (args.out2, "2（标注员 B）")):
        sheet = build_sheet(manifest, who)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(sheet)
        print(f"答案纸已生成：{path}（{n} 组）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
