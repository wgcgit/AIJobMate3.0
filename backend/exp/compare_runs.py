"""比对两次 anchor50 纯计算路径的结果 —— **逐位比**，不是比四舍五入。

⚠️ **为什么要逐位比** ✓ ✓：
「差不多」不能证明「没动」。分数是浮点，**一位不一样就是不一样** ⇒
⇒ 只有 `scores[i] == scores[j]` 全为真，才能说「基线没动」✓ ✓。

用法：
    python exp/compare_runs.py <旧目录> <新目录>
"""

from __future__ import annotations

import json
import os
import sys
from typing import Any, Dict, List


def load_dir(d: str) -> Dict[str, Dict[str, Any]]:
    out: Dict[str, Dict[str, Any]] = {}
    for fn in sorted(os.listdir(d)):
        if not fn.endswith(".json"):
            continue
        with open(os.path.join(d, fn), encoding="utf-8") as f:
            out[fn] = json.load(f)
    return out


def main() -> int:
    if len(sys.argv) < 3:
        print(__doc__)
        return 2
    old_d, new_d = sys.argv[1], sys.argv[2]
    old, new = load_dir(old_d), load_dir(new_d)

    only_old = sorted(set(old) - set(new))
    only_new = sorted(set(new) - set(old))
    common = sorted(set(old) & set(new))

    print(f"旧：{old_d}（{len(old)} 组）")
    print(f"新：{new_d}（{len(new)} 组）")
    print(f"共同组：{len(common)}")
    if only_old:
        print(f"⚠️ 只在旧的有：{only_old}")
    if only_new:
        print(f"⚠️ 只在新的有：{only_new}")

    score_mismatch: List[str] = []
    judge_mismatch: List[str] = []
    both_no_score = 0
    identical = 0

    for fn in common:
        o, n = old[fn], new[fn]
        o_s: List[Any] = o.get("scores") or []
        n_s: List[Any] = n.get("scores") or []
        if not o_s and not n_s:
            both_no_score += 1
            identical += 1
            continue
        if o_s != n_s:
            score_mismatch.append(f"{fn}：{o_s} → {n_s}")
            continue
        # 分数一样 ⇒ 再比逐条判定（分数可能撞位但判定不同）
        o_j = [(x or {}).get("judgements") for x in (o.get("逐次") or [])]
        n_j = [(x or {}).get("judgements") for x in (n.get("逐次") or [])]
        if o_j != n_j:
            judge_mismatch.append(fn)
            continue
        identical += 1

    print()
    print(f"逐位完全相同：{identical} / {len(common)}")
    print(f"两边都没出分（不出分也是同一种结果）：{both_no_score}")
    if score_mismatch:
        print(f"❌ 分数变了 {len(score_mismatch)} 组：")
        for x in score_mismatch[:10]:
            print("   ", x)
    if judge_mismatch:
        print(f"❌ 分数同但逐条判定不同 {len(judge_mismatch)} 组：{judge_mismatch[:10]}")
    if not score_mismatch and not judge_mismatch:
        print("✅ **分数与逐条判定逐位相同 ⇒ 基线没动**")
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
