"""词表 `required_signals` **串味普查** —— R-A 的探针 ✓ ✓

## 为什么要这个脚本 ✓ ✓

`required_signals` 是「这条要求在简历里被证实的证据信号」✓ ✓
⇒ **信号越泛用，一次命中就越会点亮多个不同的能力** ✓ ✗
⇒ 判定层按「命中信号数 ≥2 判满足」⇒ 泛用信号**直接把无关能力推上满足** ✓ ✗
⇒ 这是**词表内容**的问题，**口径**救不了它 ✓ ✓（口径只能管「同一能力只算一项」）。

已知的确凿一例：**tag 104「正则表达式」**的细项里混进了 `性能优化` ✓ ✓
⇒ 它是 R03「优化核心链路性能」错挂到「正则表达式」的推手 ✓ ✓。

## 两个判据 ✓ ✓

| 判据 | 含义 | 能定罪吗 |
|---|---|---|
| ① 同一个信号被多个标签共享 | 泛用词 | **能**（共享越多越泛用 ✓ ✓）|
| ② 某标签的信号恰好等于另一个标签的名字 | 分类法重叠 | **不能** —— 同族的重叠是合法的 ✓ ✗ |

⇒ 判据 ②只能出**候选清单** ✓ ✓ ⇒ **语义裁定归人**（U4）✓ ✓。

## 用法 ✓ ✓

```bash
.venv/Scripts/python.exe exp/vocab_contamination_scan.py            # 读库，出一览
.venv/Scripts/python.exe exp/vocab_contamination_scan.py --min-tags 6 # 只看被 ≥6 个标签共享的
```
"""

import argparse
import json
import os
import sys
from collections import Counter, defaultdict
from typing import Dict, List

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.db.database import SessionLocal  # noqa: E402
from app.models.tag import StandardAbilityTag  # noqa: E402


def load_tags() -> List[Dict]:
    s = SessionLocal()
    try:
        rows = s.query(StandardAbilityTag).all()
        out = []
        for t in rows:
            try:
                sigs = json.loads(t.required_signals or "[]")
            except (TypeError, ValueError):
                sigs = []
            out.append({
                "id": t.id,
                "name": t.standard_name,
                "family": t.family_id or t.level2_domain or "",
                "signals": [str(x) for x in sigs],
            })
        return out
    finally:
        s.close()


def main() -> None:
    ap = argparse.ArgumentParser(description="词表信号串味普查")
    ap.add_argument("--min-tags", type=int, default=2,
                    help="信号被几个标签共享算「泛用」（默认 2 = 全量）")
    ap.add_argument("--top", type=int, default=60, help="打印前 N 个泛用信号")
    ap.add_argument("--json", default="", help="把结果写成 JSON")
    args = ap.parse_args()

    tags = load_tags()
    print(f"=== 词表条目 {len(tags)} 条 ===\n")

    # ---- 判据 ①：共享信号
    sharers: Dict[str, List[Dict]] = defaultdict(list)
    for t in tags:
        for sig in t["signals"]:
            sharers[sig].append(t)

    shared = {sig: ts for sig, ts in sharers.items() if len(ts) >= args.min_tags}
    shared = dict(sorted(shared.items(), key=lambda kv: -len(kv[1])))

    print(f"--- 判据①：被 ≥{args.min_tags} 个标签共享的信号 {len(shared)} 个 ---")
    for sig, ts in list(shared.items())[:args.top]:
        fams = sorted({t["family"] for t in ts})
        names = [f"{t['id']}:{t['name']}" for t in ts[:6]]
        print(f"  {sig:<16} ×{len(ts):<3} 族数={len(fams):<3} {names}")

    # ---- 判据 ②：信号恰好等于另一个标签的名字（跨族才算候选）
    name_index: Dict[str, List[Dict]] = defaultdict(list)
    for t in tags:
        name_index[t["name"]].append(t)

    candidates = []
    for t in tags:
        for sig in t["signals"]:
            hits = [o for o in name_index.get(sig, []) if o["id"] != t["id"]]
            cross = [o for o in hits if o["family"] != t["family"]]
            if cross:
                candidates.append({
                    "tag_id": t["id"], "tag": t["name"], "family": t["family"],
                    "signal": sig,
                    "others": [f"{o['id']}:{o['name']}({o['family']})" for o in cross[:4]],
                })

    print(f"\n--- 判据②：信号 = 别的标签的名字（跨族）{len(candidates)} 处 ---")
    print("    ⚠️ 多数是合法的分类法重叠 ⇒ **只出候选，不定罪** ✓ ✓")
    for c in candidates[:args.top]:
        print(f"  tag {c['tag_id']} {c['tag']}({c['family']}) 的信号 {c['signal']} "
              f"= {c['others']}")

    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump({
                "shared": {sig: [t["id"] for t in ts] for sig, ts in shared.items()},
                "name_equal_candidates": candidates,
            }, f, ensure_ascii=False, indent=2)
        print(f"\n已写出: {args.json}")


if __name__ == "__main__":
    main()
