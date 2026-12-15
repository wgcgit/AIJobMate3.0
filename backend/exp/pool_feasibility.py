# -*- coding: utf-8 -*-
"""**扩样池可行性体检**（只读）⇒ ⇒ 「方案丙（换抽样框）到底能不能做、要花多少」✓✓⚠️

## 它回答什么 ⚠️⚠️

实跑报告 §24.4 给了三条可选口径：

| 方案 | 做法 |
|---|---|
| 甲 | 不扩样（留出集维持 81 组） |
| 乙 | 扩样，但只报「固定 population 的分层读数」 |
| **丙** | **换抽样框**：重新构造一个「与留出集同分布」的候选池 |

⇒ ⇒ **丙是三条里唯一能让「全体一致率」继续可比的** ⇒ ⇒ **但它到底做不做得下来？本脚本给数** ✓✓⚠️

## 两个决定性口径 ⚠️⚠️⚠️⚠️

**① 强对库存** ⇒ ⇒ 「宇宙里还有多少**没被用过**的层 A/B 对」⚠️
⇒ ⇒ 留出集 81 组的层分布是 **A 28 / B 17 / C 36**（`exp/holdout/criteria_v2_population.json` 锁死）
⇒ ⇒ **要凑出「同分布」的池子 ⇒ ⇒ 就必须有同比例的强对（A+B）** ⇒ ⇒ **库存决定上限** ✓✓

**② 抽样纪律** ⇒ ⇒ 「抽样不许看分数」⚠️⚠️
⇒ ⇒ **按「哪类 JD 能产出强对」来挑 JD ⇒ ⇒ 等于抽样看了分数** ⇒ ⇒ **违反既有纪律** ⚠️⚠️⚠️
⇒ ⇒ ⇒ ⇒ **⇒ ⇒ ⇒ ⇒ ⇒ ⇒ ⇒ ⇒ ⇒ ⇒ ⇒ ⇒ ⇒ ⇒ ⇒ ⇒ ⇒ ⇒ ⇒ ⇒ ⇒ ⇒ ⇒ ⇒ ⇒ ⇒ ⇒ ⇒ ⇒ ⇒ ⇒ ⇒ ⇒ ⇒**

⇒ ⇒ ⇒ **⇒ ⇒ ⇒ ⇒ ⇒ ⇒ ⇒ ⇒ ⇒ ⇒ ⇒ ⇒ ⇒ ⇒ ⇒ ⇒ ⇒ ⇒ ⇒ ⇒ ⇒ ⇒ ⇒ ⇒ ⇒ ⇒ ⇒ ⇒ ⇒ ⇒ ⇒ ⇒ ⇒ ⇒ ⇒ ⇒ ⇒ ⇒ ⇒ ⇒ ⇒ ⇒ ⇒ ⇒ ⇒ ⇒**

## 依赖 ✓✓

一份**离线探针产物**（`aijm_caliber_reqs.json`）⇒ ⇒ **零模型调用** ⇒ ⇒ 可复现 ✓✓
⇒ ⇒ 探针产物默认在系统临时目录下（**不写死盘符**）⇒ ⇒ **用 `--universe-reqs` 传进来** ✓✓

## 用法 ✓✓

```bash
cd backend
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/pool_feasibility.py \
    --universe-reqs "<探针产物>/aijm_caliber_reqs.json" \
    --used-manifest exp/samples/manifest_holdout81.json \
    --used-manifest exp/samples/manifest_holdout126.json \
    --used-manifest exp/samples/manifest_anchor50.json \
    --used-manifest exp/samples/manifest_dw40.json
```
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any, Dict, List, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
for _p in (HERE, BACKEND):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from criteria_v2_population import from_reqs, layer_of  # noqa: E402

SAMPLES = os.path.join(BACKEND, "exp", "samples")
DEFAULT_TARGET = os.path.join(BACKEND, "exp", "holdout", "criteria_v2_population.json")
#: 🔴 **每个 JD 配几份简历**（universe200 的构造口径）⇒ ⇒ 外推新造成本的基数 ⚠️
RESUMES_PER_JD = 20


def _manifest(name: str) -> List[Dict[str, Any]]:
    with open(os.path.join(SAMPLES, name), "r", encoding="utf-8") as fh:
        doc = json.load(fh)
    return list(doc.get("inputs") or [])


def _pairs(name: str) -> set:
    return {(it["jd"], it["resume"]) for it in _manifest(name)}


def _target_layers(path: str) -> Dict[str, Any]:
    """目标层分布（留出集 81 组的固定 population）⇒ ⇒ 锁在 `criteria_v2_population.json` ✓✓"""
    with open(path, "r", encoding="utf-8") as fh:
        doc = json.load(fh)
    counts = doc.get("各层组数") or {}
    total = sum(int(v) for v in counts.values()) or 1
    strong = int(counts.get("A", 0)) + int(counts.get("B", 0))
    return {"层分布": {k: int(v) for k, v in counts.items()},
            "总组数": total,
            "强对占比": strong / total}


def _jd_table(uni: List[Dict[str, Any]], rows: Dict[str, Dict[str, Any]],
              used: set) -> List[Dict[str, Any]]:
    """逐 JD 的层分布 + 强对（A+B）产出率 ⇒ ⇒ 「择优取用」的排序依据 ✓✓

    ⇒ ⇒ 同时给出**扣掉已用集之后**的「自由对」层分布 ⇒ ⇒ 那才是真正能拿来建池的材料 ⚠️⚠️
    """
    buckets: Dict[str, Dict[str, int]] = {}
    for it in uni:
        pr = (it["jd"], it["resume"])
        nm = it.get("name")
        if nm not in rows:
            continue
        L = layer_of(float(rows[nm]["覆盖度"]))
        b = buckets.setdefault(it["jd"], {"A": 0, "B": 0, "C": 0, "总数": 0,
                                          "fA": 0, "fB": 0, "fC": 0, "f总数": 0})
        b[L] += 1
        b["总数"] += 1
        if pr not in used:
            b["f" + L] += 1
            b["f总数"] += 1
    out = []
    for jd, b in buckets.items():
        strong = b["A"] + b["B"]
        out.append({"JD": jd, "层分布": {"A": b["A"], "B": b["B"], "C": b["C"]},
                    "对数": b["总数"], "强对数": strong,
                    "强对率": strong / b["总数"] if b["总数"] else 0.0,
                    "自由对层分布": {"A": b["fA"], "B": b["fB"], "C": b["fC"]},
                    "自由对数": b["f总数"],
                    "自由强对数": b["fA"] + b["fB"],
                    "自由强对率": ((b["fA"] + b["fB"]) / b["f总数"]) if b["f总数"] else 0.0})
    out.sort(key=lambda r: (-r["强对率"], r["JD"]))
    return out


def _best_prefix(table: List[Dict[str, Any]], target_rate: float) -> Dict[str, Any]:
    """🔴 **「按 JD 择优取用」能拿到的最强对占比上限**（JD 级选择 ⇒ 不看单对分数）⚠️⚠️

    ⇒ ⇒ 逐个 JD 按强对率降序累加 ⇒ ⇒ 算每一步的累计强对占比 ⇒ ⇒
    ⇒ ⇒ **取第一个达到目标比例的位置** ⇒ ⇒ 那就是「不动用已被用过的对、只靠换 JD 取用」的上限 ✓✓
    ⇒ ⇒ ⚠️ **但这个动作本身等于「抽样看了分数」** ⇒ ⇒ 违反既有纪律 ⚠️⚠️⚠️
    """
    acc_strong = acc_total = 0
    best = None
    for i, r in enumerate(table, 1):
        acc_strong += r["强对数"]
        acc_total += r["对数"]
        rate = acc_strong / acc_total if acc_total else 0.0
        if best is None and rate >= target_rate:
            best = {"达到目标的 JD 数": i, "累计对数": acc_total,
                    "累计强对数": acc_strong, "累计强对率": rate,
                    "用到哪些 JD": [x["JD"] for x in table[:i]]}
    #: 🔴 **同一套取法、但只用「自由对」** ⇒ ⇒ 那才是真能拿来建池的材料 ⚠️⚠️
    f_acc_strong = f_acc_total = 0
    f_best = None
    f_max = 0.0
    for i, r in enumerate(table, 1):
        f_acc_strong += r["自由强对数"]
        f_acc_total += r["自由对数"]
        rate = f_acc_strong / f_acc_total if f_acc_total else 0.0
        f_max = max(f_max, rate)
        if f_best is None and rate >= target_rate:
            f_best = {"达到目标的 JD 数": i, "累计对数": f_acc_total,
                      "累计强对数": f_acc_strong, "累计强对率": rate,
                      "用到哪些 JD": [x["JD"] for x in table[:i]]}
    return {"目标强对率": target_rate,
            "最优前缀能达到的最大强对率":
                max((sum(x["强对数"] for x in table[:i]) /
                     sum(x["对数"] for x in table[:i]))
                    for i in range(1, len(table) + 1)),
            "达到目标所需 JD 数": (best or {}).get("达到目标的 JD 数"),
            "达到目标时的累计": best,
            "🔴只看自由对": {
                "最大强对率": f_max,
                "达到目标所需 JD 数": (f_best or {}).get("达到目标的 JD 数"),
                "达到目标时的累计": f_best,
                "结论": ("🔴 **自由对的强对率上界都够不到目标** ⇒ ⇒ "
                         "**择优取用也救不了 ⇒ ⇒ 方案丙必须新造样本** ⚠️⚠️⚠️⚠️"
                         if f_best is None else "✅ 自由对里够得到")},
            "纪律": ("⚠️ **这个取法等于「抽样看了分数」** ⇒ ⇒ 与「抽样不许看分数」的纪律冲突 ⚠️⚠️⚠️ "
                     "⇒ ⇒ 要么放宽纪律（要签字），要么方案丙必须走「新造样本」那条 ⚠️")}


def _extrapolate(table: List[Dict[str, Any]], need_groups: int,
                 target_rate: float) -> Dict[str, Any]:
    """🔴 **新造样本的成本外推**（按实测的「每 JD 能产出多少强对」）⚠️⚠️

    ⇒ ⇒ 若新造的 JD 能像现有最好的 JD 那样产出强对 ⇒ ⇒ 需要几对、几个 JD ⇒ ⇒
    ⇒ ⇒ 若新造的 JD 平均只有宇宙均值 ⇒ ⇒ 需要几对、几个 JD ⇒ ⇒ **这是上下界** ✓✓
    """
    out: Dict[str, Any] = {}
    best_rate = table[0]["强对率"] if table else 0.0
    avg_rate = (sum(r["强对数"] for r in table) /
                sum(r["对数"] for r in table)) if table else 0.0
    top5 = table[:5]
    top5_rate = (sum(r["强对数"] for r in top5) /
                 sum(r["对数"] for r in top5)) if top5 else 0.0
    for label, rate in (("按最好的JD（上限）", best_rate),
                        ("按前5个JD均值", top5_rate),
                        ("按宇宙均值（下限）", avg_rate)):
        if rate <= 0:
            continue
        pairs = need_groups / rate
        jds = pairs / RESUMES_PER_JD
        out[label] = {"强对率": rate, "需要的新对数": pairs,
                      "需要的新JD数": jds,
                      "需要的新简历数": pairs * RESUMES_PER_JD}
    out["口径"] = (f"目标：新增 {need_groups} 组、层分布与留出集一致（强对占比 {target_rate:.3f}）"
                   f" ⇒ ⇒ 新造的对里也要有同比例的强对 ⇒ ⇒ "
                   f"需要对数 = 组数 ÷ 强对率 ⇒ ⇒ "
                   f"每个 JD 配 {RESUMES_PER_JD} 份简历 ⇒ ⇒ JD 数 = 对数 ÷ {RESUMES_PER_JD}")
    out["⚠️保守"] = ("新造的简历必须是真实分布、**不许为了凑覆盖度而造** ⇒ ⇒ "
                     "实际强对率可能低于实测 ⇒ ⇒ **成本应按上限那一档估** ⚠️⚠️")
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="扩样池可行性体检（只读）")
    ap.add_argument("--universe-reqs", required=True,
                    help="**universe200 的离线探针产物**（aijm_caliber_reqs.json）")
    ap.add_argument("--universe-manifest", default="manifest_universe200.json")
    ap.add_argument("--used-manifest", action="append", default=[],
                    help="**已用集**（可重复）⇒ ⇒ 用来算「还剩多少强对没被用」")
    ap.add_argument("--target", default=DEFAULT_TARGET,
                    help="目标层分布（留出集 81 组的固定 population 名单）")
    ap.add_argument("--target-groups", type=int, default=45,
                    help="要新增多少组（默认 45 ⇒ 与已备好的扩样规模一致）")
    ap.add_argument("--out", default="exp/holdout/pool_feasibility.json")
    args = ap.parse_args()

    rows = from_reqs(args.universe_reqs)
    uni = _manifest(os.path.basename(args.universe_manifest))
    used: set = set()
    for m in args.used_manifest:
        used |= _pairs(os.path.basename(m))

    tgt = _target_layers(args.target)
    target_rate = tgt["强对占比"]
    need_groups = args.target_groups

    table = _jd_table(uni, rows, used)
    total_pairs = sum(r["对数"] for r in table)
    strong_total = sum(r["强对数"] for r in table)
    strong_used = 0
    strong_free = 0
    for it in uni:
        pr = (it["jd"], it["resume"])
        nm = it.get("name")
        if nm not in rows:
            continue
        if layer_of(float(rows[nm]["覆盖度"])) == "C":
            continue
        if pr in used:
            strong_used += 1
        else:
            strong_free += 1

    stock = {
        "宇宙对数": total_pairs,
        "宇宙层分布": {"A": sum(r["层分布"]["A"] for r in table),
                       "B": sum(r["层分布"]["B"] for r in table),
                       "C": sum(r["层分布"]["C"] for r in table)},
        "强对（层A/B）总数": strong_total,
        "强对已被用": strong_used,
        "强对可用": strong_free,
        "🔴自由对层分布": {"A": sum(r["自由对层分布"]["A"] for r in table),
                           "B": sum(r["自由对层分布"]["B"] for r in table),
                           "C": sum(r["自由对层分布"]["C"] for r in table),
                           "对数": sum(r["自由对数"] for r in table)},
        "结论": ("🔴 **可用的强对 = 0** ⇒ ⇒ **现有宇宙里已经没有任何一个层 A/B 的对是自由的**"
                 " ⇒ ⇒ 「凑一个与留出集同分布的池子」在现有宇宙里**做不出来** ⚠️⚠️⚠️⚠️"
                 if strong_free == 0 else
                 f"🟢 还有 **{strong_free}** 个强对没被用 ⇒ ⇒ 池子还有材料 ⚠️"),
    }

    prefix = _best_prefix(table, target_rate)
    extrap = _extrapolate(table, need_groups, target_rate)

    feasible = stock["强对可用"] > 0
    verdict = ("🟢 **方案丙在现有宇宙里可行**（还有自由强对）⇒ ⇒ 但要过「抽样不许看分数」这关 ⚠️"
               if feasible else
               "🔴 **方案丙在现有宇宙里不可行** ⇒ ⇒ 强对（A/B）已 100% 被用光 ⇒ ⇒ "
               "**只能走「新造样本」那条** ⇒ ⇒ 成本见「新造成本外推」 ⚠️⚠️⚠️⚠️")

    doc = {
        "说明": "**扩样池可行性体检** ⇒ ⇒ 「方案丙（换抽样框）做不做得下来、要花多少」✓✓⚠️",
        "口径": ("**层规则** A=覆盖度≥0.60 · B=0.40≤覆盖度<0.60 · C=<0.40（与判据 V1 一致）"
                 " ⇒ ⇒ **目标层分布**锁在 `exp/holdout/criteria_v2_population.json`"),
        "目标": {**tgt, "目标新增组数": need_groups},
        "宇宙": {"manifest": os.path.basename(args.universe_manifest), **stock},
        "按JD产出率": table,
        "择优取用上限": prefix,
        "新造成本外推": extrap,
        "已用集": [os.path.basename(m) for m in args.used_manifest],
        "结论": verdict,
        "纪律": ("**只统计、不改任何行为** ⇒ ⇒ 生产逐位不变 ✓✓"
                 " ⇒ ⇒ **体检线是体检线、口径是口径** ⇒ ⇒ "
                 "**方案丙要不要做、要花多少 ⇒ 仍要主理人拍** ⇒ ⇒ 体检不许替代签字 ✓✓✓"),
    }
    out = args.out if os.path.isabs(args.out) else os.path.join(BACKEND, args.out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=1)

    print(f"目标强对占比 {target_rate:.3f} ⇒ 目标新增 {need_groups} 组")
    print(f"宇宙 {total_pairs} 对 ⇒ 强对 {strong_total} ⇒ 已用 {strong_used} ⇒ 可用 {strong_free}")
    print(f"择优取用：{prefix['达到目标所需 JD 数']} 个 JD ⇒ {prefix['达到目标时的累计']}")
    for k, v in extrap.items():
        if k.startswith("按"):
            print(f"  {k}: 强对率 {v['强对率']:.3f} ⇒ 新对 {v['需要的新对数']:.0f} "
                  f"⇒ 新 JD {v['需要的新JD数']:.1f}")
    print(verdict)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
