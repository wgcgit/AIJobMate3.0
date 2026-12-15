# -*- coding: utf-8 -*-
"""**定稿格**的留出集冻结件 + 50 组预判 ✓✓（2026-12-15 定稿后）

## 为什么要有这个脚本 ✓✓

留出集复核的产品侧冻结件是 **2026-12-14** 做的（`holdout60_product_scores.json`）⇒
冻结的是**四件臂 + γ=0.1** 那格 ⇒ **定稿之后它已经过期** ✓ ✗：

* 判定层从四件 → **六件**（A5/A6 实装）⇒ 行级状态变了 ⇒ 分数与档位都变了 ✓✓；
* γ 从 0.1 → **0**（`coverage_product`）⇒ 分数整体缩放 ⇒ **档位线必须跟着换** ✓✓
  （这正是 `app/core/band_lines.py` 守卫要防的「半开」）；
* 护栏 0.60 → **0.40** ⇒ 分层（A/B/C）重切 ✓✓。

⇒ **人工盲标回来时，若还拿旧冻结件去判，判的是产品已经不做的那一格** ✓ ✗
⇒ 本脚本**重冻一版**（定稿格），并把旧件留档（不删、不改）✓✓。

## 口径纪律 ✓✓

* **主尺子 = `exp/gamma_strict_ceiling.py::ceiling_strict`**（严格单调）✓✓
  —— 自由最优线允许「优秀=良好」折三档 ⇒ 与「对外四档全可达」硬约束 H-1 冲突 ✓✓；
* 拟出来的线**必须**与 `app/core/band_lines.py::PAIRED_BAND_LINES["coverage_product"]`
  **逐位相同** ⇒ 不相同就**停下报错**（⇒ 说明尺子或产品被改过，别硬跑）✓✓；
* 判决一律 vs **合并正本** `exp/labels/anchor50_human.json` ✓✓；
* **零 chat 调用**（只读探针产物、纯离线重算）；**不写库**；**不改产品代码** ✓✓；
* 50 组上的数是**预判/量级对标**，**不是留出集的数** ✓✓ ⇒ 留出集回来后只按
  `exp/holdout_eval.py::CRITERIA` 判 ✓✓。

## 用法 ✓✓

```bash
cd backend
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/holdout_final_freeze.py \
  --reqs60 "<60 组重放产物 aijm_caliber_reqs.json 的绝对路径>" \
  --reqs50 "<50 组重放产物 aijm_caliber_reqs.json 的绝对路径>"
```

⚠️ 两个路径**必须显式给绝对路径**（仓库内不写死盘符路径 ⇒ 不破仓库卫生测试）✓✓。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any, Dict, List, Optional, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, BACKEND)

from anchor_metrics import (  # noqa: E402
    BAND_LEVEL, assign_band, load_labels, spearman,
)
from fcard_combo_matrix import (  # noqa: E402
    agree, band_dist, mismatches, oof_rate, rho, run_boot, run_cv,
)
from gamma_strict_ceiling import ceiling_strict  # noqa: E402
from scale_recal_experiment import (  # noqa: E402
    _variant, load_group_rows, recompute,
)

FINAL_FREEZE_PATH = os.path.join(
    BACKEND, "exp", "holdout", "holdout60_product_scores_final.json")
LEGACY_FREEZE_PATH = os.path.join(
    BACKEND, "exp", "holdout", "holdout60_product_scores.json")
HUMAN50 = os.path.join(BACKEND, "exp", "labels", "anchor50_human.json")
MANIFEST50 = os.path.join(BACKEND, "exp", "samples", "manifest_anchor50.json")
MANIFEST60 = os.path.join(BACKEND, "exp", "samples", "manifest_holdout60.json")
THRESHOLDS = os.path.join(BACKEND, "exp", "labels", "band_thresholds.json")

#: 定稿格 = γ=0（`coverage_product`）× 现制权重口径 ✓✓
FINAL_GAMMA = 0.0
#: 定稿护栏（`app/core/config.py::COVERAGE_FLOOR`）✓✓
FINAL_FLOOR = 0.40


# ------------------------------------------------------------------ 小工具


def _read(path: str) -> Any:
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _final_spec() -> Dict[str, Any]:
    return _variant("定稿（γ=0 · 覆盖度乘积）", gamma=FINAL_GAMMA)


def _base_spec() -> Dict[str, Any]:
    """现制口径（γ=None ⇒ 不做覆盖度合成）✓✓ —— 用来算「相对优势」的基准侧 ✓✓"""
    return _variant("现制（基线）", gamma=1.0)


def _layer(cov: Optional[float]) -> str:
    if cov is None:
        return "C:C<0.40"
    if cov >= 0.60:
        return "A:C≥0.60"
    if cov >= FINAL_FLOOR:
        return "B:0.40≤C<0.60"
    return "C:C<0.40"


def _paired_lines() -> Dict[str, float]:
    """生产登记的 γ=0 配对线 ✓✓（`app/core/band_lines.py`）"""
    from app.core.band_lines import PAIRED_BAND_LINES  # noqa: PLC0415
    return dict(PAIRED_BAND_LINES["coverage_product"])


def _agree(scored: List[Tuple[str, float, int]], thr: Dict[str, float]) -> Optional[float]:
    return agree(scored, thr)


# ------------------------------------------------------------------ 50 组预判


def preview_50(reqs50: str, folds: int, reps: int, boot: int,
               seed: int) -> Dict[str, Any]:
    """定稿格在 **50 组**上的全套数（CRITERIA 口径的预判）✓✓"""
    groups = load_group_rows(reqs50)
    labels = load_labels(HUMAN50)
    manifest = _read(MANIFEST50)
    names = [i["name"] for i in manifest["inputs"]
             if i["name"] in labels and i["name"] in groups]
    if len(names) != len(manifest["inputs"]):
        raise SystemExit(f"!! 50 组没凑齐（{len(names)}）⇒ 停下。")

    spec = _final_spec()
    base_spec = _base_spec()
    thr_base = dict(_read(THRESHOLDS)["档位线"])
    sc: Dict[str, Tuple[Optional[float], Optional[float]]] = {}
    sc_base: Dict[str, Tuple[Optional[float], Optional[float]]] = {}
    for n in names:
        sc[n] = recompute(groups[n], spec)
        sc_base[n] = recompute(groups[n], base_spec)

    matrix = [(n, sc[n][0], BAND_LEVEL[labels[n]["band"]])
              for n in names if sc[n][0] is not None]
    ratio, thr = ceiling_strict(matrix)
    if not thr:
        raise SystemExit("!! 严格单调线没拟出来 ⇒ 停下。")

    # ---- 与生产登记线逐位对账（尺子/产品被动过就停下）✓✓
    registered = _paired_lines()
    diff = max(abs(thr.get(k, 0.0) - registered.get(k, 0.0))
               for k in ("优秀", "良好", "一般"))
    if diff > 1e-3:
        raise SystemExit(
            "!! 拟出来的线与生产登记线不一致（最大差 %.6f）⇒ 停下。\n"
            "   拟出：%s\n   登记：%s\n"
            "   ⇒ 要么尺子被改了，要么产品默认变了 ⇒ 先查清楚再跑，"
            "别拿两把尺子的数混着说。" % (diff, thr, registered))

    # ---- 对外集（定稿护栏 0.40）✓✓
    ext = [(n, s, l) for n, s, l in matrix if sc[n][1] >= FINAL_FLOOR]
    ext_names = [n for n, _s, _l in ext]
    # ---- 分层（按**定稿覆盖度**切，不是旧件里的旧覆盖度）✓✓
    layerA = [n for n in names if _layer(sc[n][1]).startswith("A")]
    layerB = [n for n in names if _layer(sc[n][1]).startswith("B")]
    layerC = [n for n in names if _layer(sc[n][1]).startswith("C")]

    def sub_score(ns: List[str]) -> List[Tuple[str, float, int]]:
        return [(n, sc[n][0], BAND_LEVEL[labels[n]["band"]])
                for n in ns if sc[n][0] is not None]

    # ---- 折外 CV（K 折 × reps；与 F 卡同款口径）✓✓
    # ⚠️ **只把「有分」的组进 CV** ✓✓ —— 零证据的组（跨族无证据）离线算出来是 None
    #    ⇒ 不进矩阵口径 ⇒ 也不进 CV（否则 run_cv 里会取不到分而炸）✓ ✓
    scored_names = [n for n, _s, _l in matrix]
    scored_by_name = {n: (s, l) for n, s, l in matrix}
    cv = run_cv(scored_names, scored_by_name, folds, reps, seed)

    # ---- 非兜底子集（人工档 ≠ 不匹配）/ 人工不匹配组 ✓✓
    nonfallback = [n for n in names if labels[n]["band"] != "不匹配"]
    human_mm = [n for n in names if labels[n]["band"] == "不匹配"]
    sf_nonfallback = sub_score(nonfallback)
    sf_human_mm = sub_score(human_mm)
    # ---- 误升档：人工判「不匹配」但产品给了别的档 ✓✓
    up_all = sum(1 for n, s, l in matrix
                 if l == BAND_LEVEL["不匹配"]
                 and assign_band(s, thr) != "不匹配")
    up_layerB = sum(1 for n in layerB
                    if sc[n][0] is not None
                    and labels[n]["band"] == "不匹配"
                    and assign_band(sc[n][0], thr) != "不匹配")

    bA = sub_score(layerA)
    bB = sub_score(layerB)
    return {
        "组数": len(names),
        "对外集规模": len(ext),
        "分层": {"A": len(layerA), "B": len(layerB), "C": len(layerC)},
        "档位线(严格单调)": {k: round(v, 4) for k, v in thr.items()},
        "档位线(生产登记)": {k: round(v, 4) for k, v in registered.items()},
        "线差": diff,
        "严格上限": ratio,
        "矩阵一致率": agree(matrix, thr),
        "对外一致率": agree(ext, thr),
        "对外四档分布": band_dist(ext, thr),
        "矩阵四档分布": band_dist(matrix, thr),
        "ρ": rho(matrix),
        "对外ρ": rho(ext),
        "bootstrap_矩阵": run_boot(matrix, thr, boot, seed + 1, refit=True),
        "bootstrap_对外": run_boot(ext, thr, boot, seed + 2, refit=False),
        "折外一致率_矩阵": oof_rate(cv, scored_names),
        "折外一致率_对外": oof_rate(cv, ext_names),
        "假升": mismatches(matrix, thr)[0],
        "假杀": mismatches(matrix, thr)[1],
        "对外假升": mismatches(ext, thr)[0],
        "对外假杀": mismatches(ext, thr)[1],
        "层A": {
            "组数": len(layerA),
            "一致率": _agree(bA, thr),
            "rho": rho(bA),
            "人工档分布": _band_dist_of(bA),
        },
        "层B": {
            "组数": len(layerB),
            "一致率": _agree(bB, thr),
            "rho": rho(bB),
            "人工不匹配组数": sum(1 for n in layerB if labels[n]["band"] == "不匹配"),
            "不匹配召回": _agree(sub_score([n for n in layerB
                                          if labels[n]["band"] == "不匹配"]), thr),
            "误升档数": up_layerB,
        },
        "非兜底子集": {
            "组数": len(nonfallback),
            "一致率": _agree(sf_nonfallback, thr),
        },
        "人工不匹配": {
            "组数": len(human_mm),
            "召回": _agree(sf_human_mm, thr),
            "误升档数": up_all,
        },
        "现制基准(γ=None)": {
            "回校线": thr_base,
            "矩阵一致率@回校线": agree(
                [(n, sc_base[n][0], BAND_LEVEL[labels[n]["band"]])
                 for n in names if sc_base[n][0] is not None], thr_base),
            "非兜底一致率@回校线": agree(
                [(n, sc_base[n][0], BAND_LEVEL[labels[n]["band"]])
                 for n in nonfallback if sc_base[n][0] is not None], thr_base),
        },
        "_内部": {"sc": sc, "sc_base": sc_base, "thr": thr, "labels": labels,
                 "cv": cv, "names": names},
    }


def _band_dist_of(scored: List[Tuple[str, float, int]]) -> Dict[str, int]:
    """**人工档**的分布（scored 的第三项就是人工档序号）✓✓"""
    out = {"不匹配": 0, "一般": 0, "良好": 0, "优秀": 0}
    for _n, _s, l in scored:
        for name, lvl in BAND_LEVEL.items():
            if lvl == l:
                out[name] += 1
                break
    return out


# ------------------------------------------------------------------ 60 组冻结


def freeze_60(reqs60: str, thr: Dict[str, float],
              manifest60: str = MANIFEST60) -> Dict[str, Any]:
    """按定稿格冻结 60 组的产品侧 ✓✓"""
    groups = load_group_rows(reqs60)
    manifest = _read(manifest60)
    names = [i["name"] for i in manifest["inputs"]]
    missing = [n for n in names if n not in groups]
    if missing:
        raise SystemExit(f"!! 60 组重放产物缺 {len(missing)} 组：{missing[:5]} ⇒ 停下。")

    spec = _final_spec()
    base_spec = _base_spec()
    thr_base = dict(_read(THRESHOLDS)["档位线"])
    rows: List[Dict[str, Any]] = []
    for n in names:
        s, cov = recompute(groups[n], spec)
        s_base, cov_base = recompute(groups[n], base_spec)
        layer = _layer(cov)
        rows.append({
            "name": n,
            "定稿分": s,
            "定稿覆盖度": cov,
            "定稿档(定稿线)": (assign_band(s, thr) if s is not None else None),
            "现制分": s_base,
            "现制覆盖度": cov_base,
            "现制档(回校线)": (assign_band(s_base, thr_base)
                              if s_base is not None else None),
            "出分(覆盖度≥0.6)": bool(cov is not None and cov >= 0.60),
            "出分(覆盖度≥0.4)": bool(cov is not None and cov >= FINAL_FLOOR),
            "层": layer,
        })
    doc = {
        "说明": "**留出集 60 组的定稿格冻结件**（2026-12-15 定稿后重冻）—— "
                "人工标注回来之前算好并写死；此后**不许再改产品分、不许重拟档位线** ⇒ "
                "复核结论不可事后调参。",
        "取代": os.path.basename(LEGACY_FREEZE_PATH),
        "取代原因": "旧件冻结的是**四件臂 + γ=0.1 + 护栏 0.60**；"
                    "定稿后是**六件臂 + γ=0 + 护栏 0.40** ⇒ 产品侧已换格 ⇒ 重冻。",
        "定稿格": {
            "判定层": "六件（a1+a2r+t+q+a5+a6）",
            "γ": FINAL_GAMMA,
            "γ预设": "coverage_product",
            "护栏": FINAL_FLOOR,
            "档位线": {k: round(v, 6) for k, v in thr.items()},
            "档位线出处": "exp/gamma_strict_ceiling.py::ceiling_strict，"
                          "在 50 组定稿格上拟合（严格单调）",
            "档位线对账": "与 app/core/band_lines.py::PAIRED_BAND_LINES"
                          "['coverage_product'] 逐位相同（差 < 1e-3）",
        },
        "判据（先定死）": None,   # 下面填（从 holdout_eval 导入，避免两份）
        "组数": len(rows),
        "产品侧": rows,
    }
    return doc


# ------------------------------------------------------------------ 主流程


def main() -> int:
    ap = argparse.ArgumentParser(
        description="定稿格的留出集冻结件 + 50 组预判（离线零调用）")
    ap.add_argument("--reqs60", required=True, help="60 组重放产物绝对路径")
    ap.add_argument("--reqs50", required=True, help="50 组重放产物绝对路径")
    ap.add_argument("--folds", type=int, default=5)
    ap.add_argument("--reps", type=int, default=40)
    ap.add_argument("--boot", type=int, default=2000)
    ap.add_argument("--seed", type=int, default=20261214)
    ap.add_argument("--manifest60", default=MANIFEST60,
                    help="留出集清单（60 组默认；扩样并入后用 manifest_holdout81.json）")
    ap.add_argument("--out", default=FINAL_FREEZE_PATH)
    ap.add_argument("--no-write", action="store_true", help="只出预判、不落盘")
    args = ap.parse_args()

    prev = preview_50(args.reqs50, args.folds, args.reps, args.boot, args.seed)
    thr = prev["_内部"]["thr"]

    # ---- 现制基准（相对优势那一侧）✓✓
    from holdout_eval import CRITERIA  # noqa: PLC0415
    prev["判据(先定死)"] = CRITERIA
    doc = freeze_60(args.reqs60, thr, args.manifest60)
    doc["判据（先定死）"] = CRITERIA
    doc["50 组基线上的参考数"] = {
        k: v for k, v in prev.items() if not k.startswith("_") and k != "判据(先定死)"
    }

    # ---- 打印预判表 ✓✓
    print("=== 定稿格 · 50 组预判（**不是留出集的数**）===")
    print(f"  档位线 {prev['档位线(严格单调)']} ⇒ 与生产登记线差 {prev['线差']:.2e}")
    print(f"  对外集 {prev['对外集规模']} / {prev['组数']} · 分层 A{prev['分层']['A']} "
          f"B{prev['分层']['B']} C{prev['分层']['C']}")
    print(f"  矩阵一致率 {prev['矩阵一致率']:.4f} · 对外一致率 {prev['对外一致率']:.4f}")
    print(f"  ρ {prev['ρ']:.4f} · 对外ρ {prev['对外ρ']:.4f}")
    print(f"  折外一致率 矩阵 {prev['折外一致率_矩阵']['mean']:.4f} · "
          f"对外 {prev['折外一致率_对外']['mean']:.4f}")
    print(f"  假升 {len(prev['假升'])} · 假杀 {len(prev['假杀'])} · "
          f"对外假升 {len(prev['对外假升'])} · 对外假杀 {len(prev['对外假杀'])}")
    print(f"  对外四档分布 {prev['对外四档分布']}")
    print(f"  层A：{prev['层A']['组数']} 组 · 一致率 {prev['层A']['一致率']} · "
          f"ρ {prev['层A']['rho']}")
    print(f"  层B：{prev['层B']['组数']} 组 · 一致率 {prev['层B']['一致率']} · "
          f"不匹配召回 {prev['层B']['不匹配召回']} · 误升档 {prev['层B']['误升档数']}")
    print(f"  非兜底子集 {prev['非兜底子集']['组数']} 组 · "
          f"一致率 {prev['非兜底子集']['一致率']}")
    print(f"  人工不匹配 {prev['人工不匹配']['组数']} 组 · "
          f"召回 {prev['人工不匹配']['召回']} · 误升档 {prev['人工不匹配']['误升档数']}")

    if not args.no_write:
        os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
        with open(args.out, "w", encoding="utf-8") as fh:
            json.dump(doc, fh, ensure_ascii=False, indent=1)
        n_a = sum(1 for r in doc["产品侧"] if r["层"].startswith("A"))
        n_b = sum(1 for r in doc["产品侧"] if r["层"].startswith("B"))
        n_c = sum(1 for r in doc["产品侧"] if r["层"].startswith("C"))
        print(f"\n落盘：{args.out}")
        print(f"  60 组：层A {n_a} · 层B {n_b} · 层C {n_c} · "
              f"出分(≥0.40) {sum(1 for r in doc['产品侧'] if r['出分(覆盖度≥0.4)'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
