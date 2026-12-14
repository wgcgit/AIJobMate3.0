# -*- coding: utf-8 -*-
"""立项卡 F 的**组合验收矩阵**（判定层 D 旗 × 护栏 × γ）—— 离线零 chat 调用 ✓✓

## 这个脚本做什么 ✓✓

卡 F（`backend/exp/packs/立项卡F_组合验收与档位开关_20261214.md`）§1 要求把
**判定层（D 批四件）** × **护栏（0.60 / 0.40）** × **γ（None/0/0.05/0.1/0.2/0.3）**
放在**同一次验收**里跑完，每格必报：

1. 未证明 / 挂不上 / 出分组
2. 对外集规模 + 对外四档分布（**四档全可达 = 硬约束 H-1**）
3. 对外一致率 / 矩阵一致率 / ρ
4. 折外一致率（K=5×40 重划分）+ bootstrap 95% 区间
5. 假升 / 假杀 / 真伤（真伤必须为 0）
6. 靶组状态（8 个靶组，D 批另加的 `软件测试_05` 一并报）

## 口径纪律 ✓✓

* **判决一律 vs 合并正本** `exp/labels/anchor50_human.json`（vs r2 的 0.588/0.640 只作历史参照）✓✓
* **零 chat 调用**（只读探针产物、纯离线重算）；**不写库**；**不改任何产品代码** ✓✓
* 评分复用 `exp/scale_recal_experiment.py::recompute`（复刻生产 `scoring.aggregate`）✓✓
* 档位映射 / Spearman 复用 `exp/anchor_metrics.py` ✓✓
* **档位线 = 严格单调线**（`exp/gamma_strict_ceiling.py::ceiling_strict`）✓✓
  —— 自由最优线允许「优秀=良好」折三档 ⇒ **良好档发不出来** ⇒ 与卡 §2 的
  「对外四档全可达」硬约束 H-1 冲突 ⇒ 主尺子必须用严格单调线 ✓✓
  （自由最优线同时报出，作历史对照）
* 折外一致率 / bootstrap 复用 `exp/holdout_cv_bootstrap.py` 的口径
  （K=5、重划分 40 次、seed 20261214、bootstrap 2000、训练折拟合 → 留出折评估）✓✓
* ⚠️ **护栏只决定「谁进哪一层」，不改任何一组的分数与档位归属** ⇒
  换护栏**不必重跑 CV**，只需**重切层** ⇒ CV / bootstrap 每个 (D, γ) 只算一次，
  再按护栏切对外层 ✓✓

## 用法 ✓✓

```bash
cd backend
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/fcard_combo_matrix.py \
  --probes base=<探针产物目录/base> \
           a1=<探针产物目录/a1> \
           a1+a2r=<探针产物目录/a1a2r> \
           a1+a2r+t=<探针产物目录/a1a2rt> \
           all=<探针产物目录/all> \
  --gammas 1.0 0.0 0.05 0.1 0.2 0.3 --floors 0.60 0.40
```

⚠️ **探针产物目录由 `exp/caliber_probe.py --fast --out-dir <目录>` 生成**，
**必须显式传绝对路径**（仓库内不写死盘符路径 ⇒ 不破仓库卫生测试）✓✓。
产物落盘到 `exp/aijm_paths.py::artifact_file("Fcard", ...)` ✓✓。
"""

from __future__ import annotations

import argparse
import json
import os
import random
import statistics
import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import aijm_paths  # noqa: E402
from anchor_metrics import (  # noqa: E402
    BAND_LEVEL, assign_band, fit_thresholds, load_labels, spearman,
)
from gamma_strict_ceiling import ceiling_strict  # noqa: E402
from scale_recal_experiment import (  # noqa: E402
    FROZEN_PRD_LINES, _variant, load_group_rows, recompute,
)

#: 档位序（0 = 不匹配）✓✓
BANDS = ["不匹配", "一般", "良好", "优秀"]
HUMAN_BAND = {v: k for k, v in BAND_LEVEL.items()}

#: 卡 §1 的靶组（D 批另加 `软件测试_05` 一并报）✓✓
TARGETS = [
    "软件测试_04_cross_03_java_brief",
    "UI-UX设计_04_cross_08_frontend2",
    "产品经理_05_cross_09_qa",
    "后端开发_03_cross_19_test_in_dev",
    "前端开发_01_same_08_frontend2",
    "电商后端_02_same_01_java_basic",
    "数据分析_02_same_07_data2",
    "市场营销_03_cross_12_uiux",
    "软件测试_05_cross_12_uiux",
]

#: 判定层台阶（D 批四件）✓✓
D_STEPS = ["base", "a1", "a1+a2r", "a1+a2r+t", "all"]


# ------------------------------------------------------------------ 小工具


def _pct(vals: Sequence[float], p: float) -> Optional[float]:
    if not vals:
        return None
    xs = sorted(vals)
    k = max(0, min(len(xs) - 1, int(round(p / 100.0 * (len(xs) - 1)))))
    return xs[k]


def _summ(vals: Sequence[float]) -> Dict[str, Any]:
    vals = [v for v in vals if v is not None]
    if not vals:
        return {"n": 0}
    return {
        "n": len(vals),
        "mean": sum(vals) / len(vals),
        "sd": statistics.stdev(vals) if len(vals) > 1 else 0.0,
        "p2.5": _pct(vals, 2.5),
        "p97.5": _pct(vals, 97.5),
        "min": min(vals),
        "max": max(vals),
    }


def agree(scored: Sequence[Tuple[str, float, int]],
          thr: Dict[str, float]) -> Optional[float]:
    """档位一致率 ✓✓（口径同 `scale_recal_experiment.agreement_at`）"""
    if not scored:
        return None
    hit = sum(1 for _, s, l in scored
              if BAND_LEVEL.get(assign_band(s, thr), -1) == l)
    return hit / len(scored)


def rho(scored: Sequence[Tuple[str, float, int]]) -> Optional[float]:
    if not scored:
        return None
    return spearman([s for _, s, _ in scored], [float(l) for _, _, l in scored])


def band_of(score: Optional[float], thr: Dict[str, float]) -> Optional[str]:
    if score is None or not thr:
        return None
    return assign_band(score, thr)


def band_dist(scored: Sequence[Tuple[str, float, int]],
              thr: Dict[str, float]) -> Dict[str, int]:
    """四档分布 ✓✓（只数有分的组）"""
    out = {b: 0 for b in BANDS}
    for _n, s, _l in scored:
        b = band_of(s, thr)
        if b in out:
            out[b] += 1
    return out


def mismatches(scored: Sequence[Tuple[str, float, int]],
               thr: Dict[str, float]) -> Tuple[List[str], List[str]]:
    """⇒ (假升名单, 假杀名单) ✓✓（产品档高于/低于人工档）"""
    up: List[str] = []
    dn: List[str] = []
    for n, s, l in scored:
        b = band_of(s, thr)
        if b is None:
            continue
        pb = BAND_LEVEL.get(b, -1)
        if pb == l:
            continue
        (up if pb > l else dn).append(n)
    return up, dn


# ------------------------------------------------------------------ 折外 CV


def run_cv(names: List[str],
           scored_by_name: Dict[str, Tuple[float, int]],
           folds: int, reps: int, seed: int
           ) -> Dict[str, Any]:
    """K 折 CV ⇒ 逐组命中表（训练折拟合严格线 → 留出折评估）✓✓

    与 `exp/holdout_cv_bootstrap.py` 同款口径：每次重划分把 50 组切成 K 折，
    每折用**训练折**拟合严格单调线，在**留出折**上算一致率 ✓✓。
    返回逐组的命中次数（跨 reps 汇总）⇒ 换护栏时只需重切层、不必重跑 CV ✓✓。
    """
    rng = random.Random(seed)
    hits: Dict[str, int] = {n: 0 for n in names}
    rep_matrix: List[float] = []
    per_rep_hits: List[Dict[str, int]] = []
    for _rep in range(reps):
        order = names[:]
        rng.shuffle(order)
        folds_list = [order[i::folds] for i in range(folds)]
        rep_h: Dict[str, int] = {n: 0 for n in names}
        total = 0
        got = 0
        for fold in folds_list:
            train_names = [n for n in order if n not in set(fold)]
            train = [(n, scored_by_name[n][0], scored_by_name[n][1])
                     for n in train_names]
            _ratio, thr = ceiling_strict(train)
            if not thr:
                continue
            for n in fold:
                s, l = scored_by_name[n]
                total += 1
                if BAND_LEVEL.get(assign_band(s, thr), -1) == l:
                    got += 1
                    rep_h[n] += 1
        if total:
            rep_matrix.append(got / total)
        per_rep_hits.append(rep_h)
    for n, c in hits.items():
        hits[n] = c
    return {"hits": hits, "per_rep": per_rep_hits, "matrix_rate": rep_matrix}


def oof_rate(cv: Dict[str, Any], pool: Sequence[str]) -> Dict[str, Any]:
    """按「池」（矩阵 50 组 / 对外子集）汇总折外一致率 ✓✓"""
    vals: List[float] = []
    for rep_h in cv["per_rep"]:
        if not pool:
            continue
        hit = sum(rep_h.get(n, 0) for n in pool)
        vals.append(hit / len(pool))
    return _summ(vals)


# ------------------------------------------------------------------ bootstrap


def run_boot(scored: Sequence[Tuple[str, float, int]],
             thr: Dict[str, float],
             boot: int, seed: int,
             refit: bool = True) -> Dict[str, Any]:
    """bootstrap 95% 区间 ✓✓（重采样 50 组有放回）"""
    rng = random.Random(seed)
    n = len(scored)
    a_vals: List[float] = []
    r_vals: List[float] = []
    c_vals: List[float] = []
    for _ in range(boot):
        idx = [rng.randrange(n) for _ in range(n)]
        rb = [scored[i] for i in idx]
        a = agree(rb, thr)
        r = rho(rb)
        if a is not None:
            a_vals.append(a)
        if r is not None:
            r_vals.append(r)
        if refit:
            ratio, _t = ceiling_strict(rb)
            c_vals.append(ratio)
    out = {
        "一致率": _summ(a_vals),
        "rho": _summ(r_vals),
    }
    if refit:
        out["严格上限"] = _summ(c_vals)
    return out


# ------------------------------------------------------------------ 主计算


def variant_metrics(groups: Dict[str, List[Dict[str, Any]]],
                    names: List[str],
                    labels: Dict[str, Dict],
                    gamma: float,
                    floors: Sequence[float],
                    folds: int, reps: int, boot: int, seed: int,
                    ref: Dict[str, Any],
                    ) -> Dict[str, Any]:
    """一个 (D 变体, γ) 的全部数字（护栏只切层）✓✓"""
    spec = _variant(f"γ={gamma}", gamma=gamma)
    sc: Dict[str, Tuple[Optional[float], float]] = {}
    n_unproven = 0
    n_offvocab = 0
    n_total = 0
    for n in names:
        rows = groups[n]
        s, cov = recompute(rows, spec)
        sc[n] = (s, cov)
        n_unproven += sum(1 for r in rows if r.get("state") == "简历未证明")
        n_total += len(rows)
        n_offvocab += sum(1 for r in rows if not r.get("挂上词表", True))
    matrix: List[Tuple[str, float, int]] = [
        (n, sc[n][0], BAND_LEVEL[labels[n]["band"]])
        for n in names if sc[n][0] is not None]
    strict_ceiling, thr_strict = ceiling_strict(matrix)
    thr_free, free_ceiling = fit_thresholds(matrix)

    # ---- 折外 CV（每个 (D, γ) 只跑一次，换护栏重切层）✓✓
    scored_by_name = {n: (s, l) for n, s, l in matrix}
    cv = run_cv(names, scored_by_name, folds, reps, seed)

    # ---- bootstrap（矩阵口径：带重拟合的严格上限）✓✓
    boot_mx = run_boot(matrix, thr_strict, boot, seed + 1, refit=True)

    cells: List[Dict[str, Any]] = []
    for floor in floors:
        ext = [(n, s, l) for n, s, l in matrix if sc[n][1] >= floor]
        ext_names = [n for n, _s, _l in ext]
        up_mx, dn_mx = mismatches(matrix, thr_strict)
        up_ex, dn_ex = mismatches(ext, thr_strict)
        up_free, dn_free = mismatches(matrix, thr_free)
        up_fz, dn_fz = mismatches(matrix, FROZEN_PRD_LINES)
        # 对外 bootstrap（线冻结，不重拟合 ⇒ 快）
        boot_ex = run_boot(ext, thr_strict, boot, seed + 2, refit=False)
        # ---- 靶组 ✓✓
        tgt: Dict[str, Any] = {}
        for t in TARGETS:
            if t not in sc:
                continue
            s, cov = sc[t]
            pb = band_of(s, thr_strict)
            hb = labels[t]["band"]
            tgt[t] = {
                "人工档": hb, "产品档": pb, "分": round(s, 2) if s is not None else None,
                "覆盖度": round(cov, 4),
                "状态": ("一致" if pb == hb else
                         ("假升" if BAND_LEVEL.get(pb, -1) > BAND_LEVEL.get(hb, -1)
                          else "假杀")),
                "在对外集": bool(cov >= floor),
            }
        # ---- 翻转量（相对「现制基线档」= 现制分数 + 回校线）✓✓
        ref_bands = ref["bands"]
        cand_bands = {n: band_of(sc[n][0], thr_strict) for n in names}
        flips_all = [n for n in names if ref_bands.get(n) != cand_bands.get(n)]
        union = sorted(set(ext_names) | set(ref["ext60"]))
        flips_ext = [n for n in union
                     if ref_bands.get(n) != cand_bands.get(n)
                     or ((n in ext_names) != (n in ref["ext60"]))]
        cells.append({
            "判定层": None, "γ": gamma, "护栏": floor,
            "未证明": n_unproven, "挂不上": n_offvocab, "要求数": n_total,
            "出分组": len(ext), "对外集规模": len(ext),
            "对外四档分布": band_dist(ext, thr_strict),
            "矩阵四档分布": band_dist(matrix, thr_strict),
            "产品线(严格单调)": {k: round(v, 4) for k, v in thr_strict.items()},
            "自由最优线": {k: round(v, 4) for k, v in thr_free.items()},
            "严格上限": strict_ceiling, "自由上限": free_ceiling,
            "矩阵一致率": agree(matrix, thr_strict),
            "对外一致率": agree(ext, thr_strict),
            "矩阵一致率@冻结线": agree(matrix, FROZEN_PRD_LINES),
            "对外一致率@冻结线": agree(ext, FROZEN_PRD_LINES),
            "ρ": rho(matrix), "对外ρ": rho(ext),
            "假升": up_mx, "假杀": dn_mx,
            "对外假升": up_ex, "对外假杀": dn_ex,
            "假升@自由线": up_free, "假杀@自由线": dn_free,
            "矩阵失配@冻结线": len(up_fz) + len(dn_fz),
            "折外一致率_矩阵": oof_rate(cv, names),
            "折外一致率_对外": oof_rate(cv, ext_names),
            "bootstrap_矩阵": boot_mx,
            "bootstrap_对外": boot_ex,
            "靶组": tgt,
            "翻转量_全50": len(flips_all),
            "翻转量_对外并集": len(flips_ext),
            "翻转名单_全50": flips_all,
        })
    return {
        "γ": gamma, "spec": spec, "矩阵": matrix, "sc": sc,
        "thr_strict": thr_strict, "thr_free": thr_free,
        "严格上限": strict_ceiling, "自由上限": free_ceiling,
        "cells": cells, "cv": cv,
        "未证明": n_unproven, "挂不上": n_offvocab, "要求数": n_total,
    }


def row_diff(base: Dict[str, List[Dict[str, Any]]],
             var: Dict[str, List[Dict[str, Any]]]) -> List[Dict[str, Any]]:
    """逐行 diff（state / score）⇒ 行级真伤候选清单 ✓✓"""
    out: List[Dict[str, Any]] = []
    for g, rows in base.items():
        vmap = {(r.get("req_code")): r for r in var.get(g, [])}
        for r in rows:
            v = vmap.get(r.get("req_code"))
            if v is None:
                continue
            if r.get("state") == v.get("state") and r.get("score") == v.get("score"):
                continue
            out.append({
                "组": g, "req_code": r.get("req_code"),
                "text": r.get("text"), "level": r.get("level"),
                "base_state": r.get("state"), "base_score": r.get("score"),
                "var_state": v.get("state"), "var_score": v.get("score"),
                "base_挂靠": r.get("挂靠说明"), "var_挂靠": v.get("挂靠说明"),
                "resume": r.get("resume_file") or r.get("resume"),
            })
    return out


def main() -> int:
    ap = argparse.ArgumentParser(
        description="立项卡 F 组合验收矩阵（D 旗 × 护栏 × γ，离线零调用）")
    ap.add_argument("--probes", nargs="+", required=True,
                    help="变体名=探针产物目录（绝对路径由命令行传入）")
    ap.add_argument("--labels", default=aijm_paths.human_labels())
    ap.add_argument("--manifest",
                    default=os.path.join(HERE, "samples", "manifest_anchor50.json"))
    ap.add_argument("--thresholds",
                    default=os.path.join(HERE, "labels", "band_thresholds.json"))
    ap.add_argument("--gammas", nargs="+", type=float,
                    default=[1.0, 0.0, 0.05, 0.1, 0.2, 0.3],
                    help="γ 取值；1.0 = 现制（γ=None）")
    ap.add_argument("--floors", nargs="+", type=float, default=[0.60, 0.40])
    ap.add_argument("--folds", type=int, default=5)
    ap.add_argument("--reps", type=int, default=40)
    ap.add_argument("--boot", type=int, default=2000)
    ap.add_argument("--seed", type=int, default=20261214)
    ap.add_argument("--out", default=aijm_paths.artifact_file(
        "Fcard", "fcard_matrix.json"))
    args = ap.parse_args()

    labels = load_labels(args.labels)
    manifest = json.load(open(args.manifest, encoding="utf-8"))
    thr_file = json.load(open(args.thresholds, encoding="utf-8"))
    ref_band_thr = dict(thr_file["档位线"])   # 现制回校线（翻转量参照）✓✓

    groups_by_variant: Dict[str, Dict[str, List[Dict[str, Any]]]] = {}
    for item in args.probes:
        name, _sep, path = item.partition("=")
        reqs_path = os.path.join(path, "aijm_caliber_reqs.json")
        g = load_group_rows(reqs_path)
        groups_by_variant[name] = g
        names = [i["name"] for i in manifest["inputs"]
                 if i["name"] in labels and i["name"] in g]
        print(f"[载入] {name:14s} ⇒ {len(g)} 组 / "
              f"{sum(len(v) for v in g.values())} 行 / 标注齐 {len(names)}",
              flush=True)
        if len(names) != len(manifest["inputs"]):
            print(f"!! {name} 组数不齐 ⇒ 停下。")
            return 2

    all_names = [i["name"] for i in manifest["inputs"]]
    base_name = "base" if "base" in groups_by_variant else list(groups_by_variant)[0]

    # ---- 现制基线（翻转量的统一参照：现制分数 + 回校线）✓✓
    spec_base = _variant("现制", gamma=1.0)
    sc_base = {n: recompute(groups_by_variant[base_name][n], spec_base)
               for n in all_names}
    ref = {
        "bands": {n: band_of(sc_base[n][0], ref_band_thr) for n in all_names},
        "ext60": {n for n in all_names
                  if sc_base[n][1] is not None and sc_base[n][1] >= 0.60},
        "sc": sc_base,
    }

    results: Dict[str, Any] = {}
    cells_all: List[Dict[str, Any]] = []
    for name, g in groups_by_variant.items():
        per_gamma: Dict[str, Any] = {}
        for gamma in args.gammas:
            res = variant_metrics(
                g, all_names, labels, gamma, args.floors,
                args.folds, args.reps, args.boot, args.seed, ref)
            for c in res["cells"]:
                c["判定层"] = name
            cells_all.extend(res["cells"])
            per_gamma[str(gamma)] = {
                k: v for k, v in res.items() if k != "cells"}
        results[name] = per_gamma
        print(f"[跑完] {name}", flush=True)

    # ---- 行级 diff（base → 其余 D 台阶）⇒ 真伤候选清单 ✓✓
    diffs: Dict[str, List[Dict[str, Any]]] = {}
    for name, g in groups_by_variant.items():
        if name == base_name:
            continue
        diffs[name] = row_diff(groups_by_variant[base_name], g)

    out_doc = {
        "口径": {
            "人工正本": os.path.basename(args.labels),
            "组数": len(all_names),
            "判定层台阶": list(groups_by_variant.keys()),
            "γ候选": args.gammas,
            "护栏候选": args.floors,
            "K折": args.folds, "重划分次数": args.reps,
            "bootstrap次数": args.boot, "随机种子": args.seed,
            "主尺子": "严格单调档位线（t_优秀 > t_良好 > t_一般），在 50 组矩阵上拟合",
            "参照档位线（翻转量基准）": ref_band_thr,
            "冻结PRD线": FROZEN_PRD_LINES,
            "数据源": "命令行 --probes 传入的探针产物目录（绝对路径不入库）",
        },
        "cells": cells_all,
        "行级diff": diffs,
    }
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(out_doc, fh, ensure_ascii=False, indent=1)
    print(f"\n落盘：{args.out}")
    print(f"格数：{len(cells_all)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
