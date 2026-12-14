"""立项卡 D 的**逐行变更对照**（基线 vs 各变体）✓ ✓

## 这个脚本做什么 ✓ ✓

判定层语义绑定会改**逐条要求的判定结果**（状态/分数）⇒
要验收「零真证降级、零假杀」，必须**逐行**对照，不能只看组级数字。

⇒ 读各变体的探针产物（`aijm_caliber_reqs.json`），
   按 (组, req_code) 对齐，输出：
   - **每一行**的状态/分数变化（并标出「分降」「出 J」两类风险）
   - 按组汇总：变了的行数、降分行数、出 J 行数
   - 变了的行的原文（要求文本 / 命中证据）

## 用法 ✓ ✓

```bash
cd backend
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/dcard_binding_diff.py \\
  --probes base=<探针产物目录/base> a1=<探针产物目录/a1> ...
```
"""

from __future__ import annotations

import argparse
import json
import os
from typing import Any, Dict, List, Tuple


def load_rows(out_dir: str) -> Dict[Tuple[str, str], Dict[str, Any]]:
    path = os.path.join(out_dir, "aijm_caliber_reqs.json")
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    return {(r["组"], r["req_code"]): r for r in data}


def main() -> int:
    ap = argparse.ArgumentParser(description="立项卡 D 逐行变更对照")
    ap.add_argument("--probes", nargs="+", required=True,
                    help="变体名=探针产物目录（第一个 = 基线）")
    ap.add_argument("--only", nargs="*", default=[],
                    help="只看这些组（默认全部）")
    ap.add_argument("--hits", default="",
                    help="基线的 detail_hay.json（给变了的行附上命中证据原文）")
    args = ap.parse_args()

    items = []
    for it in args.probes:
        name, _, path = it.partition("=")
        items.append((name, load_rows(path)))
    base_name, base = items[0]

    hay: Dict[Tuple[str, str], Any] = {}
    if args.hits and os.path.exists(args.hits):
        with open(args.hits, encoding="utf-8") as f:
            for h in json.load(f):
                hay[(h["组"], h["req_code"])] = h

    for name, rows in items[1:]:
        changed: List[Tuple[Tuple[str, str], Dict[str, Any], Dict[str, Any]]] = []
        for key, b in base.items():
            v = rows.get(key)
            if not v:
                continue
            if b.get("state") != v.get("state") or b.get("score") != v.get("score"):
                changed.append((key, b, v))
        by_group: Dict[str, List[Any]] = {}
        for key, b, v in changed:
            by_group.setdefault(key[0], []).append((key, b, v))
        print("=" * 110)
        print(f"=== 变更对照：{base_name} → {name}　变了 {len(changed)} 行 / "
              f"{len(by_group)} 组 ===")
        print("=" * 110)
        for g in sorted(by_group):
            if args.only and g not in args.only:
                continue
            rows_g = by_group[g]
            down = [x for x in rows_g
                    if (x[2].get("score") or 0) < (x[1].get("score") or 0)]
            outj = [x for x in rows_g
                    if x[2].get("state") == "简历未证明"
                    and x[1].get("state") != "简历未证明"]
            print(f"\n[{g}] 变 {len(rows_g)} 行（分降 {len(down)} / 出J {len(outj)}）")
            for key, b, v in rows_g:
                mark = "  ⬇分降" if (v.get("score") or 0) < (b.get("score") or 0) else ""
                print(f"  {key[1]} [{b.get('level')}] {b.get('text')}"
                      f"  ({b.get('state')}/{b.get('score')} → "
                      f"{v.get('state')}/{v.get('score')}){mark}")
                h = hay.get(key)
                if h:
                    for hit in h.get("hits") or []:
                        print(f"      · {hit.get('ev')} {hit.get('role')} "
                              f"hits={hit.get('hits')} :: {hit.get('hay')[:120]}")
        print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
