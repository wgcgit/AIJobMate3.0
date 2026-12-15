"""**验冻结件是不是还成立** ⇒ 产品侧冻结分 vs 当场重跑的尺子读数 ✓✓

## 为什么需要它 ✓✓⚠️

`exp/holdout/holdout60_product_scores_final.json` 是**人工标注回来之后要拿来对照的那份** ✓✓
⇒ ⇒ 它是**对外承诺的闸门产物** ⇒ ⇒ **一旦它跟当前尺子对不上，整条复核链作废** ⚠️⚠️

⇒ ⇒ 2026-12-17 凌晨那场「换上游输入」的事故（清库重灌把 `model_input_cache` 换了）
**正好能把这份冻结件打脏** ⇒ ⇒ ⇒ **必须验** ✓✓

## 怎么算 ✓✓

冻结件里的「定稿分」**就是尺子的「现状分数」**（`exp/holdout_eval.py --freeze` 读的就是
探针产物 `aijm_caliber_reqs.json` ⇒ 同一把尺子）✓✓
⇒ ⇒ 所以：**重跑一次留出集探针 ⇒ 逐组比「现状分数」/「覆盖度」** ⇒ 全等 ⇒ 冻结件没脏 ✓✓

## 用法 ✓✓

```bash
cd backend
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/compare_frozen_scores.py <探针产物目录>
```

⚠️ 产物目录里要有 `aijm_caliber_probe.json`（探针自己写的那个）✓✓
⚠️ 冻结件路径**默认取仓库内的** `exp/holdout/holdout60_product_scores_final.json` ✓✓
（不写死本机盘符 ⇒ 不破仓库卫生 ✓✓）
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

BACKEND = Path(__file__).resolve().parent.parent
#: **当前闸门件 = 81 组定稿格冻结件**（扩样并入后重冻）✓✓ —— 存在就优先用它 ✓✓
FROZEN_81 = BACKEND / "exp" / "holdout" / "holdout81_product_scores_final.json"
FROZEN_60 = BACKEND / "exp" / "holdout" / "holdout60_product_scores_final.json"


def _pick_frozen() -> Path:
    for p in (FROZEN_81, FROZEN_60):
        if p.is_file():
            return p
    return FROZEN_81


def main() -> None:
    if len(sys.argv) < 2:
        print("用法：compare_frozen_scores.py <探针产物目录>")
        sys.exit(1)
    out_dir = Path(sys.argv[1])
    probe_path = out_dir / "aijm_caliber_probe.json"
    if not probe_path.is_file():
        print(f"[错] 找不到探针产物：{probe_path}")
        sys.exit(1)
    frozen_path = _pick_frozen()
    if not frozen_path.is_file():
        print(f"[错] 找不到冻结件：{frozen_path}")
        sys.exit(1)

    probe = {
        r["name"]: r
        for r in json.loads(probe_path.read_text(encoding="utf-8"))["rows"]
    }
    frozen = json.loads(frozen_path.read_text(encoding="utf-8"))
    prod = frozen["产品侧"]

    same = diff = missing = 0
    details = []
    for item in prod:
        name = item["name"]
        row = probe.get(name)
        if row is None:
            missing += 1
            details.append((name, ["探针产物里没有这一组"]))
            continue
        bad = []
        # 分数：探针的「现状分数」== 产品口径
        # （2026-12-17 实跑取证：dw15_21 探针 36.961337092227 == 生产报告 36.961337092227，逐位相同）✓✓
        pv, fv = row.get("现状分数"), item.get("定稿分")
        if pv is None or fv is None:
            if pv is not fv:
                bad.append(f"现状分数(探针 {pv}) vs 定稿分(冻结 {fv})")
        elif isinstance(pv, float) and isinstance(fv, float):
            if abs(pv - fv) > 1e-9:
                bad.append(f"定稿分: {fv:.9f} → {pv:.9f}")
        elif pv != fv:
            bad.append(f"定稿分: {fv} → {pv}")
        # 覆盖度：探针行没有顶层「覆盖度」⇒ 取「各选项.a.覆盖度」
        # （a 变体不改对齐 ⇒ 它的覆盖度就是现制覆盖度）✓✓
        cov_pv = ((row.get("各选项") or {}).get("a") or {}).get("覆盖度")
        cov_fv = item.get("定稿覆盖度")
        if cov_pv is None or cov_fv is None:
            if cov_pv is not cov_fv:
                bad.append(f"覆盖度(探针 {cov_pv}) vs 定稿覆盖度(冻结 {cov_fv})")
        elif abs(cov_pv - cov_fv) > 1e-9:
            bad.append(f"定稿覆盖度: {cov_fv:.9f} → {cov_pv:.9f}")
        if bad:
            diff += 1
            details.append((name, bad))
        else:
            same += 1

    print(f"[对账] 冻结件 {frozen_path.name}（{len(prod)} 组）· 探针 {len(probe)} 组")
    print(f"[对账] **逐位相同 {same} 组** · **有差异 {diff} 组** · **探针里缺 {missing} 组**")
    for name, bad in details[:20]:
        print(f"    ✗ {name}：" + " | ".join(bad))
    if diff == 0 and missing == 0:
        print("[对账] ✅ **冻结件与当前尺子完全一致** ✓✓ ⇒ 可以放心等真人标签 ✓✓")


if __name__ == "__main__":
    main()
