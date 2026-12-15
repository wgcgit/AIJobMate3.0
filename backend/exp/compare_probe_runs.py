"""比对两次 DW40 探针的产物 ⇒ **尺子复现了吗** ✓✓

## 为什么需要它 ✓✓

2026-12-16 23:31 重灌验收样本时，`jd_15_dw` 与三份验收简历的缓存行被**新跑出来的**
（23 条）换掉了 ⇒ 而 **DW40 基线用的是 25 条那份** ⇒ ⇒ **40 组里有 20 组的上游输入变了**
⇒ ⇒ 记录在案的读数（一致率 0.550 / 假升 13 …）**不复现** ⇒ ⇒
而那些数字是**签字页下一刀提案的证据基础** ⇒ ⇒ 必须能**验回来** ✓✓

⇒ 这个脚本把「旧产物」与「重跑产物」逐组逐指标比对 ⇒ 输出「逐位相同 / 差在哪」 ✓✓

## 用法 ✓✓

```bash
./.venv/Scripts/python.exe exp/compare_probe_runs.py <旧目录> <新目录>
```
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

#: 要比的关键指标 ✓✓
FIELDS = ("现状分数", "无门槛分数", "现状矩阵分", "简历未证明条数", "要求数")


def load(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    rows = data.get("rows") or []
    return {r["name"]: r for r in rows}


def main() -> None:
    if len(sys.argv) < 3:
        print("用法：compare_probe_runs.py <旧目录> <新目录>")
        sys.exit(1)
    old = load(Path(sys.argv[1]) / "aijm_caliber_probe.json")
    new = load(Path(sys.argv[2]) / "aijm_caliber_probe.json")

    only_old = sorted(set(old) - set(new))
    only_new = sorted(set(new) - set(old))
    same = diff = 0
    detail = []
    for name in sorted(set(old) & set(new)):
        a, b = old[name], new[name]
        bad = []
        for f in FIELDS:
            va, vb = a.get(f), b.get(f)
            if isinstance(va, float) and isinstance(vb, float):
                if abs(va - vb) > 1e-9:
                    bad.append(f"{f}: {va:.6f} → {vb:.6f}")
            elif va != vb:
                bad.append(f"{f}: {va} → {vb}")
        if bad:
            diff += 1
            detail.append((name, bad))
        else:
            same += 1

    print(f"[比对] 旧 {len(old)} 组 / 新 {len(new)} 组")
    print(f"[比对] **逐位相同 {same} 组** · **有差异 {diff} 组**")
    if only_old:
        print(f"[比对] 只在旧产物里：{only_old}")
    if only_new:
        print(f"[比对] 只在新产物里：{only_new}")
    for name, bad in detail[:20]:
        print(f"    ✗ {name}：" + " | ".join(bad))
    if not detail:
        print("[比对] ✅ **完全复现** ✓✓")


if __name__ == "__main__":
    main()
