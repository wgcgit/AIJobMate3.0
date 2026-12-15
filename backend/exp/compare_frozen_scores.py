"""**验冻结件是不是还成立** ⇒ 产品侧冻结分 vs 当场重跑的尺子读数 ✓✓

## 为什么需要它 ✓✓⚠️

`exp/holdout/holdout60_product_scores_final.json` 是**人工标注回来之后要拿来对照的那份** ✓✓
⇒ ⇒ 它是**对外承诺的闸门产物** ⇒ ⇒ **一旦它跟当前尺子对不上，整条复核链作废** ⚠️⚠️

⇒ ⇒ 2026-12-17 凌晨那场「换上游输入」的事故（清库重灌把 `model_input_cache` 换了）
**正好能把这份冻结件打脏** ⇒ ⇒ ⇒ **必须验** ✓✓

## 怎么算 ✓✓

⚠️ **别拿探针产物里的「现状分数」直接比** ✓✓ —— 那是**另一个量**：
低覆盖组在探针那边是 `None`，在冻结件这边是**兜底分**（数字）⇒ 比出来会误报 36 组「有差异」⚠️⚠️

⇒ ⇒ **正确口径 = 冻结件自己的计算路径** ✓✓ ⇒ 复用
`exp/ab_binding_compare.py::score_rows`（= `recompute(rows, FINAL_SPEC)`，
`FINAL_SPEC` 就是**定稿格**：六件臂 + γ=0 + 护栏 0.40 ✓✓）
⇒ ⇒ 这也是 `ab_binding_compare.py` 自己**硬停对账**时用的那一套 ✓✓ ⇒ **同一把尺子** ✓✓

⇒ ⇒ **比对**：新产物算出的 `S`/`C` vs 冻结件里的「定稿分」/「定稿覆盖度」⇒ 全等 ⇒ 冻结件没脏 ✓✓

## 用法 ✓✓

```bash
cd backend
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/compare_frozen_scores.py <探针产物目录>
```

⚠️ 产物目录里要有 `aijm_caliber_reqs.json`（探针写的那个）✓✓
⚠️ 冻结件路径**默认取仓库内的**（81 组那版优先）✓✓（不写死本机盘符 ⇒ 不破仓库卫生 ✓✓）
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

BACKEND = Path(__file__).resolve().parent.parent
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(BACKEND))

from ab_binding_compare import score_rows  # noqa: E402  —— 冻结件同款计算路径 ✓✓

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
    reqs_path = out_dir / "aijm_caliber_reqs.json"
    if not reqs_path.is_file():
        print(f"[错] 找不到探针产物：{reqs_path}")
        sys.exit(1)
    frozen_path = _pick_frozen()
    if not frozen_path.is_file():
        print(f"[错] 找不到冻结件：{frozen_path}")
        sys.exit(1)

    # ⚠️ **冻结件同款计算路径**（`recompute(rows, FINAL_SPEC)` = 定稿格）✓✓
    scored = score_rows(str(reqs_path))
    frozen = json.loads(frozen_path.read_text(encoding="utf-8"))
    prod = frozen["产品侧"]

    same = diff = missing = 0
    details = []
    for item in prod:
        name = item["name"]
        sc = scored.get(name)
        if sc is None:
            missing += 1
            details.append((name, ["重算产物里没有这一组"]))
            continue
        bad = []
        # 分数 ✓✓（两边的 None 都要当真值比，不能当 0）
        s_new, s_frozen = sc.get("S"), item.get("定稿分")
        if s_new is None or s_frozen is None:
            if s_new is not s_frozen:
                bad.append(f"定稿分: {s_frozen} → {s_new}")
        elif abs(s_new - s_frozen) > 1e-9:
            bad.append(f"定稿分: {s_frozen:.9f} → {s_new:.9f}")
        # 覆盖度 ✓✓
        c_new, c_frozen = sc.get("C"), item.get("定稿覆盖度")
        if c_new is None or c_frozen is None:
            if c_new is not c_frozen:
                bad.append(f"定稿覆盖度: {c_frozen} → {c_new}")
        elif abs(c_new - c_frozen) > 1e-9:
            bad.append(f"定稿覆盖度: {c_frozen:.9f} → {c_new:.9f}")
        if bad:
            diff += 1
            details.append((name, bad))
        else:
            same += 1

    print(f"[对账] 冻结件 {frozen_path.name}（{len(prod)} 组）· 重算 {len(scored)} 组")
    print(f"[对账] **逐位相同 {same} 组** · **有差异 {diff} 组** · **缺 {missing} 组**")
    for name, bad in details[:20]:
        print(f"    ✗ {name}：" + " | ".join(bad))
    if diff == 0 and missing == 0:
        print("[对账] ✅ **冻结件与当前尺子完全一致** ✓✓ ⇒ 可以放心等真人标签 ✓✓")


if __name__ == "__main__":
    main()
