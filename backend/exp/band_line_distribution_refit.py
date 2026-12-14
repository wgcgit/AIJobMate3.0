# -*- coding: utf-8 -*-
"""**档位线按「分布」重拟** ⇒ 候选线表（纯离线、零 chat、零 DB 写、不改产品）✓✓

## 为什么要有这个脚本 ✓✓

主理人待办 §14.5-2：**档位开关打开之前必须重拟线 + 看分布** ✓✓
⇒ 理由：现用的登记线 `PAIRED_BAND_LINES["coverage_product"]`
（优秀 35.8182 / 良好 26.5206 / 一般 9.0297）是**按「一致率」拟合**出来的
（`exp/gamma_strict_ceiling.py::ceiling_strict` ⇒ 让 50 组锚定集上的档位最贴人工档）✓✓
⇒ **不是按分布** ⇒ 实测在对外集（24 组）上落出 **优秀 14 组 = 58%** ✓ ✗
⇒ 换句话说：**一半用户会被告知「优秀」** ⇒ 这条线不能直接开闸 ✓✓

⚠️ **这个脚本只做「测量 + 候选」** ✓✓
⇒ **不改** `app/core/band_lines.py` / `app/core/config.py` / 任何产品代码 ✓ ✓
⇒ **不改**登记线（那是主理人签字后才动的事）✓ ✓
⇒ 产物只是**一张候选表**：每个候选分布 → 一套线 → 一致率 / ρ / 假升假杀 / 折外 / 实测分布 ✓✓

## 口径纪律 ✓✓

* **权威尺子** = `exp/gamma_strict_ceiling.py::ceiling_strict`（严格单调）✓✓
  —— 登记线就是它拟合出来的 ⇒ 本脚本**在同一把尺子下**报对照行 ✓ ✓；
* **数据** = 50 组锚定集 + 六件判定层（A5/A6 已实装）探针产物 ✓✓
  ⇒ 即定稿格：判定层六件 × γ=0 × 护栏 0.40 ✓✓
  ⇒ ⚠️ **留出集 60 组不用来拟线** —— 那是盲评集，拿它拟线就污染了 ✓ ✗；
* **判决** = 合并正本 `exp/labels/anchor50_human.json` ✓✓；
* **分档** = `exp/anchor_metrics.py::assign_band`（与生产同口径）✓✓；
* **拟合口径**：在**对外集**（护栏 0.40 放出来的 24 组）的分数分布上按**目标占比**
  取分位数 ⇒ 三条线（不匹配线固定 0）✓✓
  ⇒ ⚠️ 用户实际看到的就是对外集 ⇒ **分布必须按对外集拟** ✓✓；
* **折外**（候选线专用）：K=5 × 40 次重划分（seed 20261214，与权威尺子同款）✓✓
  ⇒ **训练折**按目标占比拟合分位数 ⇒ 在**留出折**上评估 ✓✓
  ⇒ 口径上等于「未来换一批 JD 来时，这条线还灵不灵」✓✓。

## 用法 ✓✓

```bash
cd backend
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/band_line_distribution_refit.py \
  --reqs "<探针产物目录>/aijm_caliber_reqs.json" \
  --out exp/holdout/band_line_refit_candidates.json
```

⚠️ 探针产物目录**必须显式传绝对路径**（仓库内不写死盘符路径 ⇒ 不破仓库卫生测试）✓✓；
默认取 `%TEMP%/aijm_Final/A56/aijm_caliber_reqs.json`（`aijm_paths` 收口）✓✓。
"""
from __future__ import annotations

import argparse
import json
import math
import os
import random
import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import aijm_paths  # noqa: E402
from anchor_metrics import (  # noqa: E402
    BAND_LEVEL,
    assign_band,
    load_labels,
    spearman,
)
from gamma_strict_ceiling import ceiling_strict  # noqa: E402
from scale_recal_experiment import (  # noqa: E402
    FROZEN_PRD_LINES,
    _variant,
    load_group_rows,
    recompute,
)

BANDS = ["不匹配", "一般", "良好", "优秀"]
BAND_ORDER = {"不匹配": 0, "一般": 1, "良好": 2, "优秀": 3}


# ------------------------------------------------------------------ 小工具


def quantile(xs: Sequence[float], q: float) -> float:
    """线性插值分位数（q ∈ [0,1]）✓✓"""
    ys = sorted(xs)
    if not ys:
        return 0.0
    if q <= 0:
        return ys[0]
    if q >= 1:
        return ys[-1]
    pos = q * (len(ys) - 1)
    lo = int(math.floor(pos))
    hi = min(lo + 1, len(ys) - 1)
    frac = pos - lo
    return ys[lo] * (1 - frac) + ys[hi] * frac


def fit_by_target(scores: Sequence[float],
                  target: Dict[str, float]) -> Dict[str, float]:
    """按**目标占比**拟合三条线（不匹配线固定 0）✓✓

    * 优秀线 = 分位数(1 − p_优秀) ✓
    * 良好线 = 分位数(1 − p_优秀 − p_良好) ✓
    * 一般线 = 分位数(p_不匹配) ✓
    """
    p_e = max(0.0, float(target["优秀"]))
    p_g = max(0.0, float(target["良好"]))
    p_n = max(0.0, float(target.get("不匹配", 0.0)))
    t_e = quantile(scores, 1 - p_e)
    t_g = quantile(scores, 1 - p_e - p_g)
    t_m = quantile(scores, p_n)
    # 严格单调 + 不匹配地板 ⇒ 与 `assign_band` 的「>= 线」约定对齐 ✓✓
    t_m = max(t_m, 0.0)
    if t_g <= t_m:
        t_g = t_m + 1e-6
    if t_e <= t_g:
        t_e = t_g + 1e-6
    return {"优秀": t_e, "良好": t_g, "一般": t_m, "不匹配": 0.0}


def agree(scored: Sequence[Tuple[str, float, int]],
          thr: Dict[str, float]) -> Optional[float]:
    if not scored:
        return None
    hit = sum(1 for _, s, l in scored
              if BAND_LEVEL.get(assign_band(s, thr), -1) == l)
    return hit / len(scored)


def rho(scored: Sequence[Tuple[str, float, int]]) -> Optional[float]:
    if not scored:
        return None
    return spearman([s for _, s, _ in scored], [float(l) for _, _, l in scored])


def band_dist(scored: Sequence[Tuple[str, float, int]],
              thr: Dict[str, float]) -> Dict[str, int]:
    out = {b: 0 for b in BANDS}
    for _n, s, _l in scored:
        b = assign_band(s, thr)
        if b in out:
            out[b] += 1
    return out


def mismatch_names(scored: Sequence[Tuple[str, float, int]],
                    thr: Dict[str, float]) -> Dict[str, List[str]]:
    up: List[str] = []
    dn: List[str] = []
    for n, s, l in scored:
        pb = BAND_ORDER.get(assign_band(s, thr), -1)
        if pb == l:
            continue
        (up if pb > l else dn).append(n)
    return {"假升": up, "假杀": dn}


def run_cv_dist(names: List[str],
                scored_by_name: Dict[str, Tuple[float, int]],
                ext_set: set,
                target: Dict[str, float],
                folds: int, reps: int, seed: int) -> Dict[str, Any]:
    """**分布拟合线**的折外 CV：训练折拟合分位数 ⇒ 留出折评估 ✓✓"""
    rng = random.Random(seed)
    per_rep: List[Dict[str, int]] = []
    for _rep in range(reps):
        order = names[:]
        rng.shuffle(order)
        folds_list = [order[i::folds] for i in range(folds)]
        rep_h: Dict[str, int] = {n: 0 for n in names}
        for fold in folds_list:
            train = [n for n in order if n not in set(fold)]
            train_ext = [n for n in train if n in ext_set]
            if len(train_ext) < 8:
                continue
            thr = fit_by_target([scored_by_name[n][0] for n in train_ext], target)
            for n in fold:
                s, l = scored_by_name[n]
                rep_h[n] = 1 if BAND_LEVEL.get(assign_band(s, thr), -1) == l else 0
        per_rep.append(rep_h)
    return {"per_rep": per_rep}


def oof_rate(cv: Dict[str, Any], pool: Sequence[str]) -> Dict[str, Any]:
    vals: List[float] = []
    for rep_h in cv["per_rep"]:
        if not pool:
            continue
        hit = sum(rep_h.get(n, 0) for n in pool)
        vals.append(hit / len(pool))
    if not vals:
        return {}
    vs = sorted(vals)
    mean = sum(vals) / len(vals)
    sd = (sum((v - mean) ** 2 for v in vals) / len(vals)) ** 0.5
    return {
        "n": len(vals), "mean": round(mean, 4), "sd": round(sd, 4),
        "p2.5": round(vs[max(0, int(0.025 * len(vs)) - 1)], 4),
        "p97.5": round(vs[min(len(vs) - 1, int(0.975 * len(vs)))], 4),
        "min": round(vs[0], 4), "max": round(vs[-1], 4),
    }


# ------------------------------------------------------------------ 候选表


def _target(name: str, pe: float, pg: float, pm: float) -> Dict[str, Any]:
    return {"名称": name, "目标": {"优秀": pe, "良好": pg, "一般": pm,
                                   "不匹配": round(max(0.0, 1 - pe - pg - pm), 4)}}


def build_targets() -> List[Dict[str, Any]]:
    """候选目标分布（占比之和 = 1）✓✓"""
    ts = [
        _target("均衡 25/35/30/10", 0.25, 0.35, 0.30),
        _target("保守 20/40/30/10", 0.20, 0.40, 0.30),
        _target("乐观 30/35/25/10", 0.30, 0.35, 0.25),
        _target("两极 15/30/35/20", 0.15, 0.30, 0.35),
        _target("偏优秀 35/35/20/10", 0.35, 0.35, 0.20),
        _target("极保守 10/40/35/15", 0.10, 0.40, 0.35),
    ]
    # 扫一条「p_优秀」曲线（其余按 35:30:10 的比例分）⇒ 供主理人在曲线上选点 ✓✓
    for pe in (0.10, 0.15, 0.20, 0.25, 0.30, 0.35, 0.40, 0.45, 0.50, 0.55, 0.60):
        rest = 1 - pe
        pg = rest * 0.35 / 0.75
        pm = rest * 0.30 / 0.75
        ts.append(_target(f"曲线 p优={int(pe*100)}%", round(pe, 4),
                          round(pg, 4), round(pm, 4)))
    return ts


def main() -> int:
    ap = argparse.ArgumentParser(
        description="档位线按分布重拟 ⇒ 候选表（离线零 chat、不改产品）")
    ap.add_argument("--reqs", default=os.path.join(
        aijm_paths.artifact_dir("Final"), "A56", "aijm_caliber_reqs.json"),
        help="六件判定层的探针 reqs JSON（绝对路径由命令行传入）")
    ap.add_argument("--labels", default=aijm_paths.human_labels())
    ap.add_argument("--manifest",
                    default=os.path.join(HERE, "samples", "manifest_anchor50.json"))
    ap.add_argument("--gamma", type=float, default=0.0, help="γ（定稿格 = 0）")
    ap.add_argument("--floor", type=float, default=0.40, help="覆盖度护栏")
    ap.add_argument("--folds", type=int, default=5)
    ap.add_argument("--reps", type=int, default=40)
    ap.add_argument("--seed", type=int, default=20261214)
    ap.add_argument("--out", default=os.path.join(
        HERE, "holdout", "band_line_refit_candidates.json"))
    ap.add_argument("--universe-reqs", default="",
                    help="**可选**：200 组宇宙普查的探针 reqs（代表性总体）"
                         "⇒ 用它看真实流量的档位分布（分布不需要人工标签）")
    args = ap.parse_args()

    labels = load_labels(args.labels)
    manifest = json.load(open(args.manifest, encoding="utf-8"))
    groups = load_group_rows(args.reqs)
    names = [i["name"] for i in manifest["inputs"]
             if i["name"] in labels and i["name"] in groups]
    if len(names) != len(manifest["inputs"]):
        print(f"!! 组数不齐（{len(names)}/{len(manifest['inputs'])}）⇒ 停下")
        return 2

    spec = _variant(f"γ={args.gamma}", gamma=args.gamma)
    sc = {n: recompute(groups[n], spec) for n in names}
    matrix = [(n, sc[n][0], BAND_LEVEL[labels[n]["band"]])
              for n in names if sc[n][0] is not None]
    ext = [(n, s, l) for n, s, l in matrix if sc[n][1] >= args.floor]
    ext_names = [n for n, _s, _l in ext]
    ext_set = set(ext_names)
    scored_by_name = {n: (s, l) for n, s, l in matrix}
    ext_scores = [s for _n, s, _l in ext]

    # ---- 对照行：登记线（一致性拟合）⇒ 「58% 优秀」就是它 ========
    _ratio, thr_registered = ceiling_strict(matrix)
    registered = {
        "名称": "现登记线（按一致率拟合 · 权威尺子）",
        "线": {k: round(v, 4) for k, v in thr_registered.items()},
        "来源": "exp/gamma_strict_ceiling.py::ceiling_strict（与生产登记线逐位相同）",
    }
    _ratio2, thr_frozen = ceiling_strict(matrix)  # 同尺子下再取一次（留档对照）
    ref_lines = {
        "现登记线（一致率拟合）": thr_registered,
        "现制回校线（band_thresholds.json）": dict(
            json.load(open(os.path.join(HERE, "labels", "band_thresholds.json"),
                           encoding="utf-8"))["档位线"]),
        "现制冻结PRD线": dict(FROZEN_PRD_LINES),
    }

    rows: List[Dict[str, Any]] = []

    # ---- 宇宙总体（200 组普查）⇒ 代表性分布（**不需要人工标签**）========
    uni_ext: List[Tuple[str, float, int]] = []
    uni_info: Dict[str, Any] = {}
    if args.universe_reqs and os.path.exists(args.universe_reqs):
        ug = load_group_rows(args.universe_reqs)
        uni_sc = {n: recompute(ug[n], spec) for n in ug}
        uni_ext = [(n, s, -1) for n, (s, _c) in uni_sc.items()
                   if s is not None and _c >= args.floor]
        uni_info = {
            "总体规模": len(uni_sc),
            "护栏放行": len(uni_ext),
            "护栏放行占比": round(len(uni_ext) / len(uni_sc), 4) if uni_sc else None,
            "说明": "宇宙 200 组（JD 缓存 × 简历 缓存的可重放普查）⇒ "
                    "比策展过的锚定集更接近真实流量",
        }
        print(f"[宇宙] {uni_info['总体规模']} 组 ⇒ 护栏放行 "
              f"{uni_info['护栏放行']} 组（{uni_info['护栏放行占比']}）")

    def evaluate(name: str, thr: Dict[str, float],
                 target: Optional[Dict[str, float]],
                 kind: str) -> Dict[str, Any]:
        d_ext = band_dist(ext, thr)
        d_mx = band_dist(matrix, thr)
        mm_mx = mismatch_names(matrix, thr)
        mm_ex = mismatch_names(ext, thr)
        row: Dict[str, Any] = {
            "名称": name,
            "类别": kind,
            "目标分布": target,
            "线": {k: round(v, 4) for k, v in thr.items()},
            "对外实测分布": d_ext,
            "矩阵实测分布": d_mx,
            "对外优秀占比": round(d_ext["优秀"] / len(ext), 4) if ext else None,
            "矩阵一致率": agree(matrix, thr),
            "对外一致率": agree(ext, thr),
            "ρ": rho(matrix),
            "对外ρ": rho(ext),
            "假升": len(mm_mx["假升"]), "假杀": len(mm_mx["假杀"]),
            "对外假升": len(mm_ex["假升"]), "对外假杀": len(mm_ex["假杀"]),
            "假升名单": mm_mx["假升"], "假杀名单": mm_mx["假杀"],
        }
        if uni_ext:
            d_uni = band_dist(uni_ext, thr)
            row["宇宙实测分布"] = d_uni
            row["宇宙优秀占比"] = round(d_uni["优秀"] / len(uni_ext), 4) if uni_ext else None
        if target:
            cv = run_cv_dist(names, scored_by_name, ext_set, target,
                             args.folds, args.reps, args.seed)
            row["折外一致率_矩阵"] = oof_rate(cv, names)
            row["折外一致率_对外"] = oof_rate(cv, ext_names)
        return row

    # ---- 对照行（不拟合）========
    for label, thr in ref_lines.items():
        rows.append(evaluate(label, thr, None, "对照"))

    # ---- 人工档分布（对外集）⇒ 「理想目标」参考 ============
    human_dist = {b: 0 for b in BANDS}
    for _n, _s, l in ext:
        human_dist[[k for k, v in BAND_LEVEL.items() if v == l][0]] += 1
    rows.append({
        "名称": "人工档分布（对外集上的实际分布）",
        "类别": "参考",
        "目标分布": {k: round(v / len(ext), 4) for k, v in human_dist.items()},
        "对外实测分布": human_dist,
        "说明": "人工在对外集上的真实档位分布 ⇒ 如果线能完美贴合人工，"
                "产品分布就长这样 ⇒ 这是「分布目标」的理论最优参照",
    })

    # ---- 候选行（按目标占比拟合）========
    # ⚠️ **拟合总体**：有宇宙就用宇宙（更接近真实流量 ⇒ 分布目标才站得住）✓✓
    # ⇒ 没有宇宙就退回锚定集对外集（策展样本 ⇒ 分布结论只能当参考）✓ ✓
    fit_pool = [s for _n, s, _l in uni_ext] if uni_ext else [s for _n, s, _l in ext]
    fit_pool_desc = "宇宙 200 组·护栏放行子集" if uni_ext else "锚定集 50 组·对外子集"
    for t in build_targets():
        thr = fit_by_target(fit_pool, t["目标"])
        rows.append(evaluate(t["名称"], thr, t["目标"], "候选"))

    out_doc = {
        "说明": "档位线按分布重拟的候选表（纯离线、零 chat、零 DB 写、不改产品）",
        "口径": {
            "数据": "50 组锚定集 + 六件判定层（A5/A6 实装）探针产物",
            "定稿格": f"判定层六件 × γ={args.gamma} × 护栏 {args.floor}",
            "人工正本": os.path.basename(args.labels),
            "对外集规模": len(ext),
            "矩阵规模": len(matrix),
            "权威尺子": "exp/gamma_strict_ceiling.py::ceiling_strict（严格单调）",
            "分布拟合": "在对外集分数分布上按目标占比取分位数（三条线，不匹配=0）",
            "折外": f"K={args.folds} × {args.reps} 次重划分（seed {args.seed}），"
                    "训练折拟合分位数 ⇒ 留出折评估",
            "留出集未参与": "60 组盲评集不用于拟线（避免污染）",
            "分布拟合总体": fit_pool_desc,
            "宇宙总体": uni_info,
        },
        "登记线": registered,
        "候选表": rows,
    }
    out_path = os.path.abspath(args.out)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(out_doc, f, ensure_ascii=False, indent=1)

    print(f"[写出] {out_path}")
    print(f"[定稿格] γ={args.gamma} 护栏={args.floor} "
          f"对外 {len(ext)} 组 / 矩阵 {len(matrix)} 组")
    print(f"[登记线] {registered['线']}")
    print(f"[对外分布] {rows[0]['对外实测分布']} "
          f"（优秀占比 {rows[0]['对外优秀占比']}）")
    for r in rows:
        if r.get("类别") == "候选":
            print(f"  - {r['名称']:26s} 线={r['线']['优秀']:7.3f}/"
                  f"{r['线']['良好']:7.3f}/{r['线']['一般']:6.3f} "
                  f"实测={r['对外实测分布']} 对外一致率={r['对外一致率']} "
                  f"假升={r['对外假升']} 假杀={r['对外假杀']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
