"""U4：词表 `required_signals` **串味候选的分诊台** ✓ ✓

## 它干什么 ✓ ✓

R-A 的**机械那一半**已经做完（泛用信号清掉了）⇒ 剩下的是
「某条信号挂在某个标签上，**语义上说不通**」⇒ 字符串判据**定不了罪** ✓ ✗
⇒ 这一步要**逐条看语义** ✓ ✓。

这个脚本把候选连**上下文**一起摆出来（谁挂的、挂的是什么、
那个词对应的是哪个标签、那个标签属于哪一族、两边的描述各写了什么），
⇒ **一屏能判一条** ✓ ✓。

## 为什么不直接改词表 ✓ ✓

⚠️ **改词表 = 改分数基线** ⚠️ ⇒ 基线一动，锚定集那几个数要重算 ✓ ✗
⇒ ⇒ **先出清单与提案 ⇒ 人看过 ⇒ 再改** ✓ ✓。
（扫描文件原文：「分诊要人（**或有判断力的模型**）逐条过」✓ ✓）

## 用法 ✓ ✓

```bash
.venv/Scripts/python.exe exp/vocab_u4_triage.py --out <候选清单.json>
```

⚠️ **只读库，不改工作区** ✓ ✓。
"""

import argparse
import json
import os
import sys
from collections import defaultdict
from typing import Dict, List

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.db.database import SessionLocal  # noqa: E402
from app.models.tag import StandardAbilityTag  # noqa: E402


def load_tags() -> List[Dict]:
    s = SessionLocal()
    try:
        out = []
        for t in s.query(StandardAbilityTag).all():
            try:
                sigs = json.loads(t.required_signals or "[]")
            except (TypeError, ValueError):
                sigs = []
            out.append({
                "id": t.id,
                "name": t.standard_name,
                "family": t.family_id or t.level2_domain or "",
                "category": t.level1_category or "",
                "domain": t.level2_domain or "",
                "desc": (t.tag_desc or "").strip(),
                "signals": [str(x) for x in sigs],
            })
        return out
    finally:
        s.close()


def build_candidates(tags: List[Dict]) -> List[Dict]:
    """跨族「信号 = 别的标签的名字」的候选 ✓ ✓"""
    name_index: Dict[str, List[Dict]] = defaultdict(list)
    for t in tags:
        name_index[t["name"]].append(t)

    sharers: Dict[str, int] = defaultdict(int)
    for t in tags:
        for sig in t["signals"]:
            sharers[sig] += 1

    out: List[Dict] = []
    for t in tags:
        for sig in t["signals"]:
            others = [o for o in name_index.get(sig, []) if o["id"] != t["id"]]
            cross = [o for o in others if o["family"] != t["family"]]
            if not cross:
                continue
            out.append({
                "tag_id": t["id"],
                "tag": t["name"],
                "family": t["family"],
                "tag_desc": t["desc"],
                "signal": sig,
                "signal_shared_by": sharers[sig],
                "others": [
                    {"id": o["id"], "name": o["name"], "family": o["family"],
                     "desc": o["desc"]}
                    for o in cross
                ],
            })
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description="U4 串味候选分诊台")
    ap.add_argument("--out", default="", help="把候选写成 JSON")
    ap.add_argument("--limit", type=int, default=0, help="只打前 N 条")
    args = ap.parse_args()

    tags = load_tags()
    cands = build_candidates(tags)
    print(f"=== 词表 {len(tags)} 条 ⇒ 跨族同名候选 **{len(cands)} 处** ===")
    print("⚠️ **候选不是罪证** ⇒ 多数是合法的分类法重叠 ✓ ✓")
    print("⚠️ **判据**：这个信号挂在**这个**标签上，**说得通吗**？")
    print("    说得通 ⇒ 跳过；说不通 ⇒ 从这个标签的信号里摘掉 ✓ ✓\n")

    for i, c in enumerate(cands[: args.limit or len(cands)], 1):
        print(f"[{i}] tag {c['tag_id']} 「{c['tag']}」（族：{c['family']}）")
        print(f"    描述：{c['tag_desc'][:70]}")
        print(f"    信号：「{c['signal']}」（被 {c['signal_shared_by']} 个标签共享）")
        for o in c["others"][:3]:
            print(f"      ↳ 这个词是 tag {o['id']}「{o['name']}」（族：{o['family']}）的名字"
                  f"｜{o['desc'][:50]}")
        print()

    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(cands, f, ensure_ascii=False, indent=2)
        print(f"已写出: {args.out}")


if __name__ == "__main__":
    main()
