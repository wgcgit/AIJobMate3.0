"""从检索轨迹反推「泛用词黑名单」—— 数据驱动，不靠阈值猜 ✓ ✓

## 为什么要它 ✓ ✓

R-A 清泛用信号用的判据是「**被 ≥6 个标签共享 且 跨 ≥3 个能力名**」✓ ✓
⇒ ⇒ **它天生抓不到「低频但语义泛用」的词** ✓ ✗
⇒ ⇒ 例：「**结果**」只被 **1** 个标签（1058「绩效管理」）共享 ⇒ ⇒ **按阈值根本不会被清**
⇒ ⇒ **而它一个人把 17 条要求挂错了标签**（「对产品版本结果负责」→ 绩效管理）⚠️⚠️

⇒ ⇒ **所以判据得换** ⇒ ⇒ **不问「它泛不泛」，问「它实际害了几条」** ✓ ✓

## 这脚本干什么 ✓ ✓

1. **黑名单（实证）**：拿判定包里的引用证据原文 ⇒ 找出 **B 类**（判「简历未证明」，
   但**别的条目引用的证据里明明有这条要求的关键词**）⇒ ⇒ 这些是**挂错标签**的铁证
   ⇒ ⇒ 再查探针轨迹里这些要求「**靠哪个信号挂上去的**」⇒ ⇒ **那就是黑名单** ✓ ✓
2. **候选清单（待人工确认）**：50 组里所有「判未证明 + 靠信号挂上去」的要求
   ⇒ ⇒ 按挂靠依据聚合 ⇒ ⇒ **人工要看的就这几十个词** ✓ ✓

⇒ 输出两个文件：
- `泛用词黑名单.json` ⇒ 数组 ⇒ **直接喂 `AIJM_PROBE_GENERIC`**（做 (i) 实测）✓ ✓
- `泛用词候选清单.json` ⇒ 每词的伤害条数 + 挂错的例子 ⇒ **人工过一遍** ✓ ✓

## 用法 ✓ ✓

```bash
cd backend
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/derive_generic_signals.py
```

⚠️ **零模型调用** ✓ ✓ —— 只读探针跑批结果与判定包 ⇒ 不动基线 ✓ ✓。
"""

from __future__ import annotations

import json
import os
import sys
from collections import defaultdict
from typing import Any, Dict, List

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from exp.judgement_audit import _lcs_len  # noqa: E402


def main() -> int:
    here = os.path.dirname(os.path.abspath(__file__))
    pack_path = os.path.join(here, "packs", "判定包_20261203.json")
    dump_path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
        os.path.expandvars(r"%TEMP%"), "aijm_caliber", "aijm_caliber_reqs.json")
    out_dir = sys.argv[2] if len(sys.argv) > 2 else os.path.join(
        os.path.expandvars(r"%TEMP%"), "aijm_caliber")

    with open(pack_path, encoding="utf-8") as f:
        groups = json.load(f)
    with open(dump_path, encoding="utf-8") as f:
        rows = json.load(f)

    # ⇒ ⇒ **轨迹侧**：(组, req_code) → 挂靠依据 / 挂靠方式 / 标签 / 细项 ✓ ✓
    trace: Dict[tuple, Dict[str, Any]] = {}
    for r in rows:
        trace[(r.get("组"), r.get("req_code"))] = r

    # ---- ① B 类实证（判定包 20 组）⇒ ⇒ 挂错的铁证 ✓ ✓
    culprits: Dict[str, List[str]] = defaultdict(list)
    n_b = 0
    for g in groups:
        name = g.get("name")
        grows = g.get("rows") or []
        all_quotes = [(c.get("ev_code", ""), c.get("quote", ""))
                      for r in grows for c in (r.get("cited") or [])]
        for r in grows:
            if (r.get("state") or "") != "简历未证明":
                continue
            text = r.get("text") or ""
            best = ("", 0)
            for ev_code, q in all_quotes:
                ov = _lcs_len(text, q)
                if ov > best[1]:
                    best = (f"{ev_code}: {q}", ov)
            if best[1] < 4:
                continue
            n_b += 1
            t = trace.get((name, r.get("req_code"))) or {}
            basis = t.get("挂靠依据")
            if not basis:
                continue
            culprits[basis].append(
                f"{name}/{r.get('req_code')}「{text}」"
                f" ← 挂到 {t.get('tag_id')}「{t.get('tag_name')}」"
                f"（靠 {t.get('挂靠方式')}）"
            )

    print(f"判定包 {len(groups)} 组　B 类（挂错标签的铁证）{n_b} 条")
    print()
    print("=== 实证黑名单：靠它挂上去、结果挂错了的信号 ===")
    for sig, lst in sorted(culprits.items(), key=lambda kv: -len(kv[1])):
        print(f"  「{sig}」　害了 {len(lst)} 条")
        for x in lst[:4]:
            print(f"      {x}")

    black = sorted(culprits.keys())
    black_path = os.path.join(out_dir, "泛用词黑名单.json")
    with open(black_path, "w", encoding="utf-8") as f:
        json.dump(black, f, ensure_ascii=False, indent=1)
    print()
    print(f"黑名单 {len(black)} 个词 ⇒ 已写入 {black_path}")
    print(f"⇒ 跑 (i)：`AIJM_PROBE_GENERIC={black_path} python exp/caliber_probe.py ...`")

    # ---- ② 候选清单（50 组全量）⇒ ⇒ 人工过一遍的那份 ✓ ✓
    cand: Dict[str, List[str]] = defaultdict(list)
    for r in rows:
        if (r.get("state") or "") != "简历未证明":
            continue
        if (r.get("挂靠方式") or "") != "signal":
            continue
        basis = r.get("挂靠依据")
        if not basis:
            continue
        cand[basis].append(
            f"{r.get('组')}/{r.get('req_code')}「{r.get('text')}」"
            f" ← {r.get('tag_id')}「{r.get('tag_name')}」"
        )
    print()
    print("=== 候选清单：50 组里「判未证明 + 靠信号挂上去」的挂靠依据 ===")
    for sig, lst in sorted(cand.items(), key=lambda kv: -len(kv[1]))[:40]:
        print(f"  「{sig}」　{len(lst)} 条　例：{lst[0]}")
    cand_path = os.path.join(out_dir, "泛用词候选清单.json")
    with open(cand_path, "w", encoding="utf-8") as f:
        json.dump({k: v for k, v in sorted(cand.items(),
                                          key=lambda kv: -len(kv[1]))},
                  f, ensure_ascii=False, indent=1)
    print()
    print(f"候选清单 {len(cand)} 个词 ⇒ 已写入 {cand_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
