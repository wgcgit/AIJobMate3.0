# -*- coding: utf-8 -*-
"""γ=0.1 候选的**泛化性复核** —— K 折交叉验证 + Bootstrap 置信区间（离线零 chat 调用）。

## 为什么做这个 ✓ ✓

「可达上限」= **在这 50 组上穷举档位线**得到的**样本内统计量** ⇒
**天然含参数拟合的乐观偏置** ✓✓ —— 三条阈值线就是在同一批 50 组上拟出来的，
所以「0.820」不能直接对外承诺 ✓✓。本脚本量化这个偏置：

1. **K 折交叉验证**（K=5，多次随机重划分）：
   每折**只用训练折拟合**档位线 ⇒ 在**留出折**上评估档位一致率与 ρ ✓✓；
   报「留出折一致率均值 ± 标准差 / 95% 区间」与
   「样本内上限 − 留出折均值 = 乐观偏置量级」✓✓。
2. **Bootstrap**（≥2000 次重采样）：现制/γ=0.1 的一致率与 ρ 的 95% 区间，
   并用**配对重采样**回答「0.820 与 0.720 的差距在抽样噪声下稳不稳」✓✓。

## 口径纪律 ✓ ✓ —— **不重写口径**，全部复用既有工具

* 评分：`exp/scale_recal_experiment.py::recompute`（复刻生产 `scoring.aggregate`）
* 自由最优线：`exp/scale_recal_experiment.py::ceiling_fast`
  （= `exp/anchor_metrics.py::fit_thresholds` 的等价快版）
* 严格单调线：`exp/gamma_strict_ceiling.py::ceiling_strict`
* 档位映射 / Spearman：`exp/anchor_metrics.py::assign_band` / `spearman`
* 人工正本：`exp/labels/anchor50_human.json`（**合并正本**，非 r1/r2）

⚠️ **ρ 与一致率要分开看** ✓✓ —— ρ 是「分数序 vs 人工档序」的秩相关，
**与档位线无关 ⇒ 不含拟合偏置** ✓✓；被拟合污染的只有**一致率** ✓✓。

## 用法 ✓ ✓

```bash
cd backend
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/holdout_cv_bootstrap.py \
  --reqs <aijm_caliber_reqs.json 的绝对路径>
```

⚠️ `--reqs` **必须显式给绝对路径**（仓库内不写死盘符路径 ⇒ 不破仓库卫生测试）✓✓。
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

from anchor_metrics import (  # noqa: E402
    BAND_LEVEL, DEFAULT_THRESHOLDS, assign_band, fit_thresholds, load_labels,
    spearman,
)
from gamma_strict_ceiling import ceiling_strict  # noqa: E402
from scale_recal_experiment import (  # noqa: E402
    _variant, ceiling_fast, load_group_rows, recompute,
)

#: 冻结的档位线（γ=0.1 在 50 组上拟合的**严格单调**线）———
#: 跑批脚本会在运行时用同一把尺子重算并对账 ✓✓
GAMMA_FROZEN_LINE_KEYS = ("优秀", "良好", "一般", "不匹配")

#: 复现校验用 —— 治理后 post3 基线（γ 重扫包 §1/§2.2 的权威数）
BASELINE_REF = {
    "现制": {"自由上限": 0.720, "严格上限": 0.720, "rho": 0.7429, "出分组": 17},
    "γ=0.1": {"自由上限": 0.820, "严格上限": 0.820, "rho": 0.8504, "出分组": 17},
}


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
    mean = sum(vals) / len(vals)
    sd = statistics.stdev(vals) if len(vals) > 1 else 0.0
    return {
        "n": len(vals),
        "mean": mean,
        "sd": sd,
        "p2.5": _pct(vals, 2.5),
        "p97.5": _pct(vals, 97.5),
        "min": min(vals),
        "max": max(vals),
    }


def _agree(scored: Sequence[Tuple[str, float, int]],
           thr: Dict[str, float]) -> Optional[float]:
    """档位一致率 ✓✓（口径同 `scale_recal_experiment.agreement_at`）"""
    if not scored:
        return None
    hit = sum(1 for _, s, l in scored
              if BAND_LEVEL.get(assign_band(s, thr), -1) == l)
    return hit / len(scored)


def _rho(scored: Sequence[Tuple[str, float, int]]) -> Optional[float]:
    if not scored:
        return None
    return spearman([s for _, s, _ in scored], [l for _, _, l in scored])


def _fit(train: List[Tuple[str, float, int]], kind: str
         ) -> Tuple[Dict[str, float], float]:
    """按 arm 的拟合方式在**训练折**上拟合档位线 ✓✓。

    kind = "free"  → `ceiling_fast`（= `fit_thresholds` 等价快版）
    kind = "strict" → `ceiling_strict`（t_优秀 > t_良好 > t_一般）
    """
    if kind == "strict":
        ratio, thr = ceiling_strict(train)
        return thr, ratio
    ratio, thr = ceiling_fast(train)
    return thr, ratio


def main() -> int:
    ap = argparse.ArgumentParser(
        description="γ=0.1 候选的泛化性复核：K 折 CV + Bootstrap（离线零调用）")
    ap.add_argument("--reqs", required=True,
                    help="aijm_caliber_reqs.json 的绝对路径（样本内重放产物）")
    ap.add_argument("--labels", default=os.path.join(
        HERE, "labels", "anchor50_human.json"))
    ap.add_argument("--manifest", default=os.path.join(
        HERE, "samples", "manifest_anchor50.json"))
    ap.add_argument("--thresholds", default=os.path.join(
        HERE, "labels", "band_thresholds.json"))
    ap.add_argument("--out", default=os.path.join(
        HERE, "holdout", "cv_bootstrap_report.json"))
    ap.add_argument("--reps", type=int, default=40, help="K 折重划分次数（≥20）")
    ap.add_argument("--folds", type=int, default=5)
    ap.add_argument("--boot", type=int, default=2000, help="bootstrap 次数（≥2000）")
    ap.add_argument("--seed", type=int, default=20261214)
    args = ap.parse_args()

    labels = load_labels(args.labels)
    groups = load_group_rows(args.reqs)
    manifest = json.load(open(args.manifest, encoding="utf-8"))
    names = [i["name"] for i in manifest["inputs"]
             if i["name"] in labels and i["name"] in groups]
    if len(names) != len(manifest["inputs"]):
        print(f"!! 组数不齐（{len(names)}/{len(manifest['inputs'])}）⇒ 停下。")
        return 2

    # ---- 打分（现制 / γ=0.1）✓✓ ----
    spec_base = _variant("现制（基线）")
    spec_g01 = _variant("C γ=0.1", gamma=0.1)
    sc_base = {n: recompute(groups[n], spec_base) for n in names}
    sc_g01 = {n: recompute(groups[n], spec_g01) for n in names}

    scored_base = [(n, sc_base[n][0], BAND_LEVEL[labels[n]["band"]])
                   for n in names if sc_base[n][0] is not None]
    scored_g01 = [(n, sc_g01[n][0], BAND_LEVEL[labels[n]["band"]])
                  for n in names if sc_g01[n][0] is not None]

    # ---- 样本内参考数（= γ 重扫包的权威数）✓✓ ----
    ref: Dict[str, Any] = {}
    raw_lines: Dict[str, Dict[str, float]] = {}
    for tag, scored, spec in (("现制", scored_base, spec_base),
                              ("γ=0.1", scored_g01, spec_g01)):
        thr_f, ratio_f = fit_thresholds(scored)
        ratio_s, thr_s = ceiling_strict(scored)
        raw_lines[tag] = {"自由": dict(thr_f), "严格": dict(thr_s)}
        cov60 = sum(1 for n in names if sc_base[n][1] >= 0.60)
        ref[tag] = {
            "有分组数": len(scored),
            "自由最优线": {k: round(v, 4) for k, v in thr_f.items()},
            "自由上限": ratio_f,
            "严格单调线": {k: round(v, 4) for k, v in thr_s.items()},
            "严格上限": ratio_s,
            "rho": _rho(scored),
            "出分组数（覆盖度≥0.6）": cov60,
        }
        # 快版与 `fit_thresholds` 的等价性对账（口径纪律：同一把尺子）
        fast_ratio, fast_thr = ceiling_fast(scored)
        ok_fast = (abs(fast_ratio - ratio_f) < 1e-9
                   and all(abs(fast_thr[k] - thr_f[k]) < 1e-9
                           for k in thr_f))
        print(f"[样本内 · {tag}] 自由上限 {ratio_f:.4f} 严格上限 {ratio_s:.4f} "
              f"ρ {_rho(scored):.4f} 出分组 {cov60}/50 "
              f"（ceiling_fast 对账 {'✓' if ok_fast else '✗'}）")
        print(f"    自由线 {ref[tag]['自由最优线']}")
        print(f"    严格线 {ref[tag]['严格单调线']}")

    # 对账（跑批脚本自证口径没跑偏）
    for tag in ("现制", "γ=0.1"):
        for key, field in (("自由上限", "自由上限"), ("严格上限", "严格上限")):
            got = ref[tag][field]
            want = BASELINE_REF[tag][key]
            flag = "✓" if abs(got - want) < 1e-6 else "✗ 不一致！"
            print(f"    对账 {tag}/{key}: 实算 {got:.4f} vs 基线 {want:.4f} {flag}")

    # ---- 冻结档位线（现制的两条 + γ=0.1 的严格线）✓✓ ----
    thr_file = json.load(open(args.thresholds, encoding="utf-8"))
    thr_recal = dict(thr_file["档位线"])
    thr_prod = dict(DEFAULT_THRESHOLDS)
    thr_g01_frozen = {k: raw_lines["γ=0.1"]["严格"][k]
                      for k in GAMMA_FROZEN_LINE_KEYS}

    # ---- arm 表 ✓✓ ----
    # fit: None=冻结线；"free"/"strict"=训练折拟合
    arms: List[Dict[str, Any]] = [
        {"id": "A1", "名": "现制 · 生产默认线（80/60/40，冻结）",
         "score": "base", "fit": None, "thr": thr_prod},
        {"id": "A2", "名": "现制 · 回校线（66.2/55.88/39.68，冻结）",
         "score": "base", "fit": None, "thr": thr_recal},
        {"id": "B1", "名": "现制 · 训练折拟合（自由最优）",
         "score": "base", "fit": "free"},
        {"id": "B2", "名": "现制 · 训练折拟合（严格单调）",
         "score": "base", "fit": "strict"},
        {"id": "C1", "名": "γ=0.1 · 冻结线（50 组严格线，冻结）",
         "score": "g01", "fit": None, "thr": thr_g01_frozen},
        {"id": "C2", "名": "γ=0.1 · 训练折拟合（自由最优）",
         "score": "g01", "fit": "free"},
        {"id": "C3", "名": "γ=0.1 · 训练折拟合（严格单调）",
         "score": "g01", "fit": "strict"},
    ]

    scored_by = {"base": scored_base, "g01": scored_g01}
    by_name = {"base": {n: (s, l) for n, s, l in scored_base},
               "g01": {n: (s, l) for n, s, l in scored_g01}}

    # ---- K 折 CV ✓✓ ----
    rng = random.Random(args.seed)
    rep_data: Dict[str, Dict[str, List[float]]] = {
        a["id"]: {"oof": [], "test": [], "train": [], "rho_test": []}
        for a in arms}
    per_rep_gap: Dict[str, List[float]] = {a["id"]: [] for a in arms}

    for rep in range(args.reps):
        order = names[:]
        rng.shuffle(order)
        for arm in arms:
            oof_hit = oof_n = 0
            test_acc: List[float] = []
            train_acc: List[float] = []
            rho_test: List[float] = []
            pool = [n for n in order if n in by_name[arm["score"]]]
            folds = [pool[i::args.folds] for i in range(args.folds)]
            for fold in folds:
                train_names = [n for n in pool if n not in set(fold)]
                train = [(n, by_name[arm["score"]][n][0],
                          by_name[arm["score"]][n][1]) for n in train_names]
                test = [(n, by_name[arm["score"]][n][0],
                         by_name[arm["score"]][n][1]) for n in fold]
                if arm["fit"] is None:
                    thr = dict(arm["thr"])
                else:
                    thr, _ratio = _fit(train, arm["fit"])
                if not thr:
                    continue
                tr_acc = _agree(train, thr)
                te_acc = _agree(test, thr)
                if tr_acc is not None:
                    train_acc.append(tr_acc)
                if te_acc is not None:
                    test_acc.append(te_acc)
                r = _rho(test)
                if r is not None:
                    rho_test.append(r)
                for n, s, l in test:
                    oof_n += 1
                    if BAND_LEVEL.get(assign_band(s, thr), -1) == l:
                        oof_hit += 1
            if oof_n:
                rep_data[arm["id"]]["oof"].append(oof_hit / oof_n)
            if test_acc:
                rep_data[arm["id"]]["test"].extend(test_acc)
            if train_acc:
                rep_data[arm["id"]]["train"].extend(train_acc)
            if rho_test:
                rep_data[arm["id"]]["rho_test"].extend(rho_test)
            if train_acc and test_acc:
                per_rep_gap[arm["id"]].append(
                    (sum(train_acc) / len(train_acc)) - (sum(test_acc) / len(test_acc)))

    print("\n" + "=" * 104)
    print("=== ① K 折交叉验证（K=%d，重复 %d 次随机重划分，%d 组）===" % (
        args.folds, args.reps, len(names)))
    print("=" * 104)
    print(f"{'arm':<6}{'臂':<34}{'折外一致率(均值±sd)':>22}"
          f"{'折外95%区间':>18}{'折内一致率':>12}{'落差':>9}{'折外ρ':>9}")
    cv_rows = []
    for arm in arms:
        d = rep_data[arm["id"]]
        oof = _summ(d["oof"])
        tr = _summ(d["train"])
        gap = _summ(per_rep_gap[arm["id"]])
        rho_s = _summ(d["rho_test"])
        ci = (f"[{oof.get('p2.5', 0):.3f}, {oof.get('p97.5', 0):.3f}]")
        print(f"{arm['id']:<6}{arm['名']:<34}"
              f"{oof.get('mean', 0):>14.4f}±{oof.get('sd', 0):.4f}"
              f"{ci:>18}{tr.get('mean', 0):>12.4f}"
              f"{gap.get('mean', 0):>9.4f}{rho_s.get('mean', 0):>9.4f}")
        cv_rows.append({
            "id": arm["id"], "名": arm["名"],
            "折外一致率": oof, "折内一致率": tr,
            "训练折-留出折落差": gap, "留出折ρ": rho_s,
        })

    # 乐观偏置：样本内上限 − 折外一致率
    bias: Dict[str, Any] = {}
    for arm_id, tag, field in (("B1", "现制", "自由上限"),
                               ("B2", "现制", "严格上限"),
                               ("C2", "γ=0.1", "自由上限"),
                               ("C3", "γ=0.1", "严格上限")):
        in_sample = ref[tag][field]
        oof_mean = rep_data[arm_id]["oof"]
        m = (sum(oof_mean) / len(oof_mean)) if oof_mean else None
        bias[arm_id] = {
            "名": next(a["名"] for a in arms if a["id"] == arm_id),
            "样本内上限": in_sample,
            "折外一致率均值": m,
            "乐观偏置": (in_sample - m) if m is not None else None,
        }
        print(f"  乐观偏置 {arm_id}（{tag} · {field}）："
              f"样本内 {in_sample:.4f} − 折外 {m:.4f} = {in_sample - m:+.4f}")

    # ---- ② Bootstrap ✓✓ ----
    print("\n" + "=" * 104)
    print(f"=== ② Bootstrap（{args.boot} 次重采样，50 组有放回）===")
    print("=" * 104)
    boot: Dict[str, List[float]] = {
        "现制·回校线一致率": [], "现制·生产默认线一致率": [],
        "γ=0.1·冻结线一致率": [], "现制·rho": [], "γ=0.1·rho": [],
        "现制·自由上限": [], "现制·严格上限": [],
        "γ=0.1·自由上限": [], "γ=0.1·严格上限": [],
        "Δ上限(γ0.1−现制)·自由": [], "Δ上限(γ0.1−现制)·严格": [],
        "Δ一致率(冻结线 γ0.1−现制)": [],
    }
    brng = random.Random(args.seed + 1)
    n = len(names)
    for _ in range(args.boot):
        idx = [brng.randrange(n) for _ in range(n)]
        rb = [scored_base[i] for i in idx]
        rg = [scored_g01[i] for i in idx]
        a_recal = _agree(rb, thr_recal)
        a_prod = _agree(rb, thr_prod)
        a_g = _agree(rg, thr_g01_frozen)
        r_b = _rho(rb)
        r_g = _rho(rg)
        c_b_free, _t1 = ceiling_fast(rb)   # ⚠️ 与 fit_thresholds 等价（快版，O(1) 内层）
        c_b_strict, _t2 = ceiling_strict(rb)
        c_g_free, _t3 = ceiling_fast(rg)
        c_g_strict, _t4 = ceiling_strict(rg)
        if a_recal is not None:
            boot["现制·回校线一致率"].append(a_recal)
        if a_prod is not None:
            boot["现制·生产默认线一致率"].append(a_prod)
        if a_g is not None:
            boot["γ=0.1·冻结线一致率"].append(a_g)
        if r_b is not None:
            boot["现制·rho"].append(r_b)
        if r_g is not None:
            boot["γ=0.1·rho"].append(r_g)
        boot["现制·自由上限"].append(c_b_free)
        boot["现制·严格上限"].append(c_b_strict)
        boot["γ=0.1·自由上限"].append(c_g_free)
        boot["γ=0.1·严格上限"].append(c_g_strict)
        boot["Δ上限(γ0.1−现制)·自由"].append(c_g_free - c_b_free)
        boot["Δ上限(γ0.1−现制)·严格"].append(c_g_strict - c_b_strict)
        if a_recal is not None and a_g is not None:
            boot["Δ一致率(冻结线 γ0.1−现制)"].append(a_g - a_recal)

    boot_rows = []
    for key, vals in boot.items():
        s = _summ(vals)
        print(f"  {key:<26} 均值 {s.get('mean', 0):.4f}  95%区间 "
              f"[{s.get('p2.5', 0):.4f}, {s.get('p97.5', 0):.4f}]")
        boot_rows.append({"指标": key, **s})

    d_free = boot["Δ上限(γ0.1−现制)·自由"]
    d_strict = boot["Δ上限(γ0.1−现制)·严格"]
    print(f"\n  ⇒ 「0.820 − 0.720 = 0.10」的差距在重采样下："
          f"自由口径 Δ 的 95% 区间 [{_pct(d_free, 2.5):.4f}, {_pct(d_free, 97.5):.4f}]"
          f"（>0 的比例 {sum(1 for v in d_free if v > 0) / len(d_free):.1%}）；"
          f"严格口径 Δ 的 95% 区间 [{_pct(d_strict, 2.5):.4f}, {_pct(d_strict, 97.5):.4f}]"
          f"（>0 的比例 {sum(1 for v in d_strict if v > 0) / len(d_strict):.1%}）")

    out_doc = {
        "口径": {
            "数据源": os.path.basename(args.reqs),
            "数据源路径": "命令行参数 --reqs 传入（绝对路径不入库，避免写死本机路径）",
            "人工正本": os.path.basename(args.labels),
            "组数": len(names),
            "K折": args.folds, "重复次数": args.reps, "bootstrap次数": args.boot,
            "随机种子": args.seed,
            "冻结档位线": {
                "现制·生产默认线": thr_prod,
                "现制·回校线": thr_recal,
                "γ=0.1·冻结线": thr_g01_frozen,
            },
        },
        "样本内参考数": ref,
        "K折交叉验证": cv_rows,
        "乐观偏置": bias,
        "Bootstrap": boot_rows,
        "说明": [
            "ρ 与档位线无关 ⇒ 不含拟合偏置；被拟合污染的只有档位一致率。",
            "Bootstrap 的「上限」是**在重采样样本上重新拟合**得到的 ⇒ 本身偏乐观；"
            "看的是**配对差值**的区间。",
        ],
    }
    out_path = os.path.join(args.out)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump(out_doc, fh, ensure_ascii=False, indent=1)
    print(f"\n落盘：{out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
