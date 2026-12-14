# -*- coding: utf-8 -*-
"""**护栏 0.40 下的 γ 选型折外复核** —— 补 γ 定选的决定性一格（离线零 chat 调用）

## 为什么要有这个脚本 ✓ ✓

γ 定选表（`exp/gamma_select_dual_criteria.py` ⇒ `/d/tmp/.../gamma_select.json`）
里的 **CV 折外对外一致率是在「护栏 0.60」（对外集 17 组）下算的** ✓ ✗
⇒ 而**推荐格是「护栏 0.40」（对外集 26 组）** ✓ ✓
⇒ **折外那一格在 0.40 下从没算过** ✓ ✗

⚠️ 为什么这格要紧 ✓ ✓：
留出复核批已经证过 —— **样本内 0.820 ⇒ 折外 0.760**（乐观偏置 ≈0.06）✓ ✓
⇒ 推荐格样本内 **0.885** ⇒ 折外大概 **0.82 上下** ⇒ **仍 ≥0.75 吗？必须实测** ✓ ✓
（E 批给 0.40 的数全是**样本内** + bootstrap 下沿 0.769 ✓，bootstrap **不拟合线**，
  所以它测不到「线本身是不是过拟合了」⇒ **折外才是这里的尺子** ✓ ✓）

## 口径纪律 ✓ ✓ —— 不重写口径，全部复用既有工具

* 判定层产物：`--reqs` 指向**治理后 post3** 的 `aijm_caliber_reqs.json` ✓ ✓
* 治理地板：**全治12**（`A1 A3 A7 A5 A6a A6b A2r6 A2r7 A2r8 T1 T2 T3`）✓ ✓
* 聚合：`must_veto_sim.build_scores`（outJ 诚实语义 + 覆盖合成 `S×(γ+(1−γ)C)`）✓ ✓
* 拟合 / 分档 / CV：`must_veto_sim.fit_strict_veto` / `band_level` /
  `gamma_select_dual_criteria.cv_dual`（**线在训练折上拟合、在留出折上评估**）✓ ✓
* 人工正本：`exp/labels/anchor50_human.json`（**合并正本**，r2 仅历史参照）✓ ✓

## 判据 ✓ ✓

* 判据①：矩阵折外 ≥0.75 且 对外折外 ≥0.75 ✓ ✓
* 判据②（更硬）：**对外四档全可达** —— 在**护栏 0.40** 下才有「不匹配」档可发 ✓ ✓

## 用法 ✓ ✓

```bash
cd backend
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/gamma_floor040_cv.py \
  --reqs <治理后 post3 的 aijm_caliber_reqs.json 绝对路径>
```

⚠️ `--reqs` **必须显式给绝对路径**（仓库内不写死盘符路径 ⇒ 不破仓库卫生测试）✓ ✓
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any, Dict, List, Optional

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import aijm_paths  # noqa: E402
from anchor_metrics import load_labels  # noqa: E402
from gamma_select_dual_criteria import (  # noqa: E402
    FULL12, GAMMAS, cv_dual,
)
from must_veto_sim import (  # noqa: E402
    BANDS, LV, apply_cap, band_level, build_scores, ceiling_for,
)
from scale_recal_experiment import _variant, load_group_rows  # noqa: E402

#: 覆盖度护栏候选值 ✓ ✓（**不是**治理地板 —— 地板固定全治12）✓ ✓
GUARDRAILS = (0.60, 0.40)


def _strict_lines(scored) -> tuple:
    from must_veto_sim import fit_strict_veto

    _hit, thr, _info = fit_strict_veto(scored)
    return thr


def _cell(groups, names, labels, gamma: float, guard: float,
          floor: List[str]) -> Dict[str, Any]:
    """一个格：γ × 护栏 ⇒ 样本内 + 折外 + 四档分布 ✓ ✓"""
    spec = _variant(f"γ={gamma}", gamma=gamma)
    scores, cov = build_scores(groups, names, spec, floor)
    caps = {n: None for n in names}                     # S0 = 无否决位 ✓ ✓

    # ---- 对外集 = 覆盖度 ≥ 护栏 ✓ ✓（**护栏翻 ⇒ 对外集变 ⇒ 折外口径跟着变**）✓ ✓
    ext = {n for n in names if cov.get(n) is not None and cov[n] >= guard}
    scored = [(n, scores[n], LV[labels[n]["band"]], caps.get(n))
              for n in names if scores.get(n) is not None]

    # ---- 样本内：全局（矩阵）拟合线 ⇒ 对外一致率 + 四档分布 ✓ ✓
    hit_m, thr = ceiling_for(scores, labels, caps)
    cnt = {b: 0 for b in BANDS}
    e_hit = 0
    for n in sorted(ext):
        lvl = apply_cap(band_level(scores[n], thr), caps.get(n))
        cnt[BANDS[lvl]] += 1
        e_hit += 1 if BANDS[lvl] == labels[n]["band"] else 0

    # ---- 折外：线在训练折上拟合、在留出折上评估 ✓ ✓
    cv = cv_dual(scores, labels, caps, ext)

    missing = [b for b in BANDS if cnt[b] == 0]
    return {
        "γ": gamma,
        "护栏": guard,
        "对外组数": len(ext),
        "矩阵样本内上限": hit_m,
        "对外一致率_样本内": (e_hit / len(ext)) if ext else 0.0,
        "对外四档分布": cnt,
        "对外缺失档": missing,
        "对外四档全可达": not missing,
        "CV折外矩阵": cv["折外矩阵"],
        "CV折外矩阵_最小": cv["折外矩阵_最小"],
        "CV折外对外": cv["折外对外"],
        "CV折外对外_最小": cv["折外对外_最小"],
        "线": {k: round(v, 4) for k, v in thr.items()},
        "判据①一致率": (cv["折外矩阵"] >= 0.75 and cv["折外对外"] >= 0.75),
        "判据②四档全可达": not missing,
        "双判据满足": (cv["折外矩阵"] >= 0.75 and cv["折外对外"] >= 0.75
                       and not missing),
    }


def main() -> int:
    ap = argparse.ArgumentParser(
        description="护栏 0.40 下的 γ 选型折外复核（离线零调用）")
    ap.add_argument("--reqs", required=True,
                    help="治理后 post3 的 aijm_caliber_reqs.json 绝对路径")
    ap.add_argument("--labels", default=aijm_paths.human_labels())
    ap.add_argument("--manifest", default=os.path.join(
        HERE, "samples", "manifest_anchor50.json"))
    ap.add_argument("--out", default=os.path.join(
        HERE, "holdout", "gamma_floor040_cv.json"))
    ap.add_argument("--floor", choices=("full12", "none"), default="full12",
                    help="治理地板：full12=再叠 12 条模拟治法；"
                         "none=判定层产物自带治法（如 D 旗实装产物）")
    ap.add_argument("--tag", default="", help="本次运行的标注（写进产物）")
    args = ap.parse_args()

    floor = FULL12 if args.floor == "full12" else []

    labels = load_labels(args.labels)
    groups = load_group_rows(args.reqs)
    manifest = json.load(open(args.manifest, encoding="utf-8"))
    names = [i["name"] for i in manifest["inputs"]
             if i["name"] in labels and i["name"] in groups]
    if len(names) != 50:
        print(f"!! 50 组没凑齐（{len(names)}）⇒ 停下。")
        return 2

    rows: List[Dict[str, Any]] = []
    print("=" * 116)
    print("=== γ × 护栏 的折外复核（治理地板=全治12，S0=无否决位，口径=合并正本）===")
    print("=" * 116)
    for guard in GUARDRAILS:
        for gamma in GAMMAS:
            c = _cell(groups, names, labels, gamma, guard, floor)
            rows.append(c)
            d = c["对外四档分布"]
            print(f"  护栏 {guard:.2f} γ={gamma:<5} 对外 {c['对外组数']:2d} 组｜"
                  f"样本内 对外 {c['对外一致率_样本内']:.3f} 矩阵 {c['矩阵样本内上限']:.3f}｜"
                  f"折外 对外 {c['CV折外对外']:.3f}(min {c['CV折外对外_最小']:.3f}) "
                  f"矩阵 {c['CV折外矩阵']:.3f}｜"
                  f"四档 {d['不匹配']}/{d['一般']}/{d['良好']}/{d['优秀']}"
                  f"{'' if c['对外四档全可达'] else ' ←缺' + ','.join(c['对外缺失档'])}｜"
                  f"双判据 {'✓' if c['双判据满足'] else '✗'}")

    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump({
            "口径": "合并正本 anchor50_human.json",
            "治理地板": list(floor),
            "治理地板口径": args.floor,
            "标注": args.tag,
            "否决位": "S0（无）",
            "护栏候选": list(GUARDRAILS),
            "γ候选": list(GAMMAS),
            "行": rows,
        }, f, ensure_ascii=False, indent=2)
    print(f"\n⇒ 已写：{args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
