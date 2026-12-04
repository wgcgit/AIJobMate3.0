"""标签级归因 —— 「词表信号贴简历」那条活的**可交付清单** ✓ ✓

## 这脚本干什么 ✓ ✓

判定包里「简历未证明」那 633 条里，**602 条是挂上了词表的** ⇒ ⇒
问题不是「挂不上」，是「**挂上了但细项匹配不到**」⇒ ⇒
**要修的是词表那 1346 个标签的 `required_signals`** ✓ ✓。

⇒ ⇒ **但「1346 条全改」是不可交付的工作量** ⇒ ⇒ **先找出真正有问题的那些** ✓ ✓：

本脚本把 1215 条要求按**挂到的标签**聚合 ⇒ 对每个标签算：

| 指标 | 含义 |
|---|---|
| 挂到它的要求数 | 这个标签被用得有多广 |
| 其中判「简历未证明」的 | **贴不上简历的次数** ⇒ 越高越毒 |
| 贴不上的比例 | **毒度** ⇒ 判「简历未证明」/ 全部 |
| 它自己的 `required_signals` | 细项原文 ⇒ 可以直接看哪条细项贴不上简历 |

⇒ ⇒ 输出**按毒度排序的标签清单** ⇒ ⇒
**这就是「要改哪几条词表」的答案** ✓ ✓ ⇒ 人工只改这些 ⇒ 工作量从 1346 降到几十 ✓ ✓。

## 用法 ✓ ✓

```bash
cd backend
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/vocab_signal_audit.py
```

⚠️ **零模型调用** ✓ ✓ —— 上游走缓存，判定走纯计算 ⇒ 不动基线 ✓ ✓。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import defaultdict
from typing import Any, Dict, List

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

DEFAULT_DUMP = os.path.join(
    os.path.expandvars(r"%TEMP%"), "aijm_caliber", "aijm_caliber_reqs.json"
)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dump", default=DEFAULT_DUMP)
    ap.add_argument("--top", type=int, default=40)
    args = ap.parse_args()

    with open(args.dump, encoding="utf-8") as f:
        rows: List[Dict[str, Any]] = json.load(f)

    by_tag: Dict[str, Dict[str, Any]] = {}
    unaligned_miss: List[Dict[str, Any]] = []

    for r in rows:
        tid = r.get("tag_id")
        name = r.get("tag_name")
        state = r.get("state")
        if not tid:
            if state == "简历未证明":
                unaligned_miss.append(r)
            continue
        key = f"{tid}|{name}"
        e = by_tag.setdefault(key, {
            "tag_id": tid, "tag_name": name, "tag_family": r.get("tag_family"),
            "required_signals": r.get("tag_signals") or [],
            "挂到它的要求数": 0, "判未证明": 0, "判部分满足": 0, "判满足": 0,
            "未证明的要求": [],
        })
        e["挂到它的要求数"] += 1
        if state == "简历未证明":
            e["判未证明"] += 1
            e["未证明的要求"].append({
                "组": r.get("组"), "req_code": r.get("req_code"),
                "要求": r.get("text"),
            })
        elif state == "部分满足":
            e["判部分满足"] += 1
        elif state == "满足":
            e["判满足"] += 1

    for e in by_tag.values():
        n = max(e["挂到它的要求数"], 1)
        e["贴不上比例"] = e["判未证明"] / n
        e["判过的要求数"] = e["判满足"] + e["判部分满足"] + e["判未证明"]

    # ⇒ ⇒ **按毒度排序** ✓ ✓ ——「贴不上的绝对条数」为主序（改一条标签能救几条要求）
    ranked = sorted(
        by_tag.values(),
        key=lambda e: (-e["判未证明"], -e["贴不上比例"], -e["挂到它的要求数"]),
    )

    total_req = len(rows)
    total_unproven = sum(1 for r in rows if r.get("state") == "简历未证明")
    total_tagged = sum(e["挂到它的要求数"] for e in by_tag.values())

    print(f"要求总数 {total_req}　判「简历未证明」{total_unproven} 条")
    print(f"挂上词表的 {total_tagged} 条　其中判未证明 "
          f"{total_unproven - len(unaligned_miss)} 条"
          f"（挂不上词表却也未证明的 {len(unaligned_miss)} 条）")
    print()
    print(f"=== 毒标签榜（前 {args.top}）===")
    print("（毒度 = 挂到它的要求里判「简历未证明」的条数 ⇒ 改它能救回几条要求）")
    for e in ranked[:args.top]:
        if e["判未证明"] == 0:
            break
        print(f"  {e['判未证明']:>3} 条未证明 / 共 {e['挂到它的要求数']:>2} 条"
              f"（{e['贴不上比例'] * 100:>5.1f}%）　tag {e['tag_id']}"
              f"「{e['tag_name']}」")
        print(f"       细项：{'、'.join(e['required_signals'][:8]) or '（空）'}")
        for u in e["未证明的要求"][:3]:
            print(f"       ✗ {u['组']}/{u['req_code']}　「{u['要求']}」")

    # ⇒ ⇒ **哪些细项一次都没命中过** ⇒ ⇒ **直接可用的改写清单** ✓ ✓
    never_hit: Dict[str, Dict[str, Any]] = {}
    for e in by_tag.values():
        if e["判未证明"] == 0:
            continue
        for sig in e["required_signals"]:
            d = never_hit.setdefault(sig, {"标签数": 0, "标签名": [], "未证明条数": 0})
            d["标签数"] += 1
            d["未证明条数"] += e["判未证明"]
            if len(d["标签名"]) < 3:
                d["标签名"].append(f"{e['tag_id']}「{e['tag_name']}」")

    print()
    print("=== 挂在「有未证明」的标签上、且最常拖后腿的细项（前 30）===")
    for sig, d in sorted(never_hit.items(),
                         key=lambda kv: -kv[1]["未证明条数"])[:30]:
        print(f"  「{sig}」　关联 {d['标签数']} 个标签　累计拖后腿 {d['未证明条数']} 条"
              f"　标签：{'、'.join(d['标签名'])}")

    out = os.path.join(os.path.dirname(args.dump), "词表毒标签_20261204.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump({
            "要求总数": total_req, "判未证明": total_unproven,
            "毒标签": ranked, "细项累计": never_hit,
            "挂不上词表却未证明": unaligned_miss,
        }, f, ensure_ascii=False, indent=1)
    print()
    print(f"已写入 {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
