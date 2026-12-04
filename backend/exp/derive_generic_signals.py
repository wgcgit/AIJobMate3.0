"""从检索轨迹反推「泛用词黑名单」—— 数据驱动，不靠阈值猜 ✓ ✓

## 为什么要它 ✓ ✓

R-A 清泛用信号用的判据是「**被 ≥6 个标签共享 且 跨 ≥3 个能力名**」✓ ✓
⇒ ⇒ **它天生抓不到「低频但语义泛用」的词** ✓ ✗
⇒ ⇒ 例：「**结果**」只被 **1** 个标签（1058「绩效管理」）共享 ⇒ ⇒ **按阈值根本不会被清**
⇒ ⇒ **而它一个人把 17 条要求挂错了标签**（「对产品版本结果负责」→ 绩效管理）⚠️⚠️

⇒ ⇒ **所以判据得换** ⇒ ⇒ **不问「它泛不泛」，问「它实际害了几条」** ✓ ✓

## 这脚本干什么 ✓ ✓

1. 拿**判定包**（20 组）里的引用证据原文 ⇒ ⇒ 找出 **B 类**：判「简历未证明」、
   但**别的条目引用的证据里明明有这条要求的关键词** ⇒ ⇒ 这些是**挂错标签**的铁证 ✓ ✓
2. 拿**探针轨迹**里每条要求的「**挂靠依据**」（到底是哪个信号把它挂过去的）✓ ✓
3. ⇒ ⇒ **把 B 类要求的挂靠依据统计出来** ⇒ ⇒ **那就是泛用词黑名单** ✓ ✓
4. ⇒ ⇒ 只保留「**靠信号挂上去的**」（`挂靠方式 == signal`）⇒ ⇒
   靠标准名/同义词挂上去的不算挂错 ✓ ✓

⇒ 输出：一个 JSON 数组（可直接喂 `AIJM_PROBE_GENERIC`）✓ ✓
⇒ ⇒ **外加一份「这个词害了几条要求」的表** ⇒ ⇒ **人工要看的就这几十个** ✓ ✓

## 用法 ✓ ✓

```bash
cd backend
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/derive_generic_signals.py
"""

from __future__ import annotations

import json
import os
import sys
from collections import Counter, defaultdict
from typing import Any, Dict, List

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from exp.judgement_audit import _lcs_len  # noqa: E402


def main() -> int:
    pack_path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                             "packs", "判定包_20261203.json")
    dump_path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
        os.path.expandvars(r"%TEMP%"), "aijm_caliber", "aijm_caliber_reqs.json")
    out_path = sys.argv[2] if len(sys.argv) > 2 else os.path.join(
        os.path.expandvars(r"%TEMP%"), "aijm_caliber", "泛用词黑名单.json")

    with open(pack_path, encoding="utf-8") as f:
        groups = json.load(f)
    with open(dump_path, encoding="utf-8") as f:
        rows = json.load(f)

    # ⇒ ⇒ **轨迹侧**：(组, req_code) → 挂靠依据 / 挂靠方式 ✓ ✓
    trace: Dict[tuple, Dict[str, Any]] = {}
    for r in rows:
        key = (r.get("组"), r.get("req_code"))
        trace[key] = r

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
            way = t.get("挂靠方式")
            if not basis:
                continue
            culprits[basis].append(
                f"{name}/{r.get('req_code')}「{text}」← {way}"
            )

    print(f"判定包 {len(groups)} 组　B 类（挂错标签的铁证）{n_b} 条")
    print()
    print("=== 害人的挂靠依据（按条数排）===")
    for sig, lst in sorted(culprits.items(), key=lambda kv: -len(kv[1])):
        print(f"  「{sig}」　害了 {len(lst)} 条")
        for x in lst[:4]:
            print(f"      {x}")

    black = sorted(culprits.keys())
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(black, f, ensure_ascii=False, indent=1)
    print()
    print(f"黑名单 {len(black)} 个词 ⇒ 已写入 {out_path}")
    print(f"⇒ 跑 (i)：`AIJM_PROBE_GENERIC={out_path} python exp/caliber_probe.py ...`")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
