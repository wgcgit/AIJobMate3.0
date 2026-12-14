"""立项卡 D 的**逐步增量指标**（双口径）✓ ✓

## 这个脚本做什么 ✓ ✓

卡 §3.1 要求「**双口径报告**」：每一步都要同时给
**现制（γ=None）** 与 **γ=0.1（严格单调档位线）** 两套数字
—— 治理批的教训是「只在现制上看 ⇒ 会误判『没效果』」✓✓。

⇒ 它读各变体的**探针产物**（`exp/caliber_probe.py --fast` 的输出目录），
   用**判决一律 vs 合并正本**（`exp/labels/anchor50_human.json`）算：
   - 四数：未证明 / 挂不上 / 出分组 / 失配
   - 可达上限（自由最优线，`fit_thresholds`）
   - 假升 / 假杀逐组名单
   - 冻结 PRD 档位线下的**矩阵一致率**（50 组）与**对外一致率**（出分组）
   - ρ（Spearman）

## 用法 ✓ ✓

```bash
cd backend
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/dcard_binding_metrics.py \\
  --probes base=<探针产物目录/base> \\
           a1=<探针产物目录/a1> \\
           a1+a2r=<探针产物目录/a1a2r> \\
           a1+a2r+t=<探针产物目录/a1a2rt> \\
           a1+a2r+t+q=<探针产物目录/all>

  ⚠️ **探针产物目录由 `exp/caliber_probe.py --fast --out-dir <目录>` 生成**
  （每个变体一个目录；产物目录**不进仓库**、不覆盖 `%TEMP%/aijm_caliber`）✓✓。
```
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any, Dict, List, Optional, Tuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from anchor_metrics import BAND_LEVEL, assign_band, load_labels  # noqa: E402
from gamma_rescan_audit import judge  # noqa: E402
from scale_recal_experiment import (  # noqa: E402
    FROZEN_PRD_LINES,
    _variant,
    agreement_at,
    recompute,
    rho_of,
)

COVERAGE_FLOOR = 0.60


def _variant_gamma(gamma: Optional[float]) -> Dict[str, Any]:
    """现制 = γ 1.0（`S×(γ+(1−γ)C)` 在 γ=1 时就是 S 本身）✓✓"""
    return _variant("现制" if gamma is None else f"γ={gamma}", gamma=gamma or 1.0)


def load_probe(out_dir: str) -> Tuple[Dict[str, List[Dict[str, Any]]], Dict[str, Any]]:
    """读探针产物 ⇒ (逐组逐要求行, 逐组汇总) ✓✓"""
    reqs_path = os.path.join(out_dir, "aijm_caliber_reqs.json")
    probe_path = os.path.join(out_dir, "aijm_caliber_probe.json")
    with open(reqs_path, encoding="utf-8") as f:
        reqs = json.load(f)
    with open(probe_path, encoding="utf-8") as f:
        probe = json.load(f)
    groups: Dict[str, List[Dict[str, Any]]] = {}
    for r in reqs:
        groups.setdefault(r["组"], []).append(r)
    return groups, probe


def metrics(groups: Dict[str, List[Dict[str, Any]]],
            labels: Dict[str, Dict], gamma: Optional[float]) -> Dict[str, Any]:
    """⇒ 一个口径下的全部指标 ✓✓"""
    spec = _variant_gamma(gamma)
    names = [n for n in groups if n in labels]
    sc: Dict[str, Tuple[Optional[float], float]] = {}
    mx_scored: List[Tuple[str, float, int]] = []
    ext_scored: List[Tuple[str, float, int]] = []
    n_unproven = 0
    n_offvocab = 0
    n_total = 0
    for n in names:
        rows = groups[n]
        s_raw, cov = recompute(rows, spec)
        sc[n] = (s_raw, cov)
        lvl = BAND_LEVEL[labels[n]["band"]]
        n_unproven += sum(1 for r in rows if r.get("state") == "简历未证明")
        n_total += len(rows)
        n_offvocab += sum(1 for r in rows if not r.get("挂上词表", True))
        if s_raw is not None:
            mx_scored.append((n, s_raw, lvl))
            if cov >= COVERAGE_FLOOR:
                ext_scored.append((n, s_raw, lvl))

    thr, ceiling, detail = judge(names, labels, sc)
    up = [n for n, d in detail.items() if not d["一致"] and d["序差"] > 0]
    dn = [n for n, d in detail.items() if not d["一致"] and d["序差"] < 0]
    # ⚠️ **两套线各报一次** ✓✓：
    #   「上限线」= fit_thresholds 拟合出来的那条（**与「上限/失配」同一把尺子**
    #   ⇒ 卡 §3.2 常引的 矩阵 0.580 / 对外 0.471 就是这一套）；
    #   「冻结线」= FROZEN_PRD_LINES（PRD 冻结分位线，产线口径）。
    mx_ag = agreement_at(mx_scored, thr)
    ext_ag = agreement_at(ext_scored, thr)
    mx_ag_fz = agreement_at(mx_scored, FROZEN_PRD_LINES)
    ext_ag_fz = agreement_at(ext_scored, FROZEN_PRD_LINES)
    rho = rho_of(mx_scored)
    return {
        "上限": ceiling,
        "失配": len(up) + len(dn),
        "假升": up,
        "假杀": dn,
        "未证明": n_unproven,
        "挂不上": n_offvocab,
        "要求数": n_total,
        "出分组": len(ext_scored),
        "矩阵一致率": mx_ag,
        "对外一致率": ext_ag,
        "矩阵一致率@冻结线": mx_ag_fz,
        "对外一致率@冻结线": ext_ag_fz,
        "ρ": rho,
        "档位线": thr,
        "明细": detail,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="立项卡 D 逐步增量指标（双口径）")
    ap.add_argument("--probes", nargs="+", required=True,
                    help="变体名=探针产物目录（可多个）")
    ap.add_argument("--labels",
                    default="exp/labels/anchor50_human.json")
    ap.add_argument("--targets", nargs="*", default=[
        "软件测试_04_cross_03_java_brief",
        "UI-UX设计_04_cross_08_frontend2",
        "产品经理_05_cross_09_qa",
        "后端开发_03_cross_19_test_in_dev",
    ])
    args = ap.parse_args()

    labels = load_labels(args.labels)
    variants: List[Tuple[str, Dict[str, List[Dict[str, Any]]], Dict[str, Any]]] = []
    for item in args.probes:
        name, _, path = item.partition("=")
        groups, probe = load_probe(path)
        variants.append((name, groups, probe))
        print(f"[载入] {name:14s} {path} ⇒ {len(groups)} 组 / "
              f"{sum(len(v) for v in groups.values())} 条要求", flush=True)

    results: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for name, groups, _probe in variants:
        for cn, gamma in (("现制", None), ("γ=0.1", 0.1)):
            results[(name, cn)] = metrics(groups, labels, gamma)

    print()
    print("=" * 118)
    print("=== 立项卡 D 逐步增量表（判决口径 = 人工合并正本 anchor50_human.json）===")
    print("=" * 118)
    header = (f"{'步骤':14s} {'口径':7s} {'上限':>6s} {'失配':>4s} "
              f"{'假升':>4s} {'假杀':>4s} {'未证明':>6s} {'挂不上':>6s} "
              f"{'出分组':>6s} {'矩阵':>6s} {'对外':>6s} {'ρ':>6s} "
              f"{'矩阵@冻':>8s} {'对外@冻':>8s}")
    print(header)
    print("-" * 118)
    for name, _g, _p in variants:
        for cn in ("现制", "γ=0.1"):
            m = results[(name, cn)]
            print(f"{name:14s} {cn:7s} {m['上限']:6.3f} {m['失配']:4d} "
                  f"{len(m['假升']):4d} {len(m['假杀']):4d} {m['未证明']:6d} "
                  f"{m['挂不上']:6d} {m['出分组']:6d} "
                  f"{m['矩阵一致率']['rate']:6.3f} "
                  f"{m['对外一致率']['rate']:6.3f} "
                  f"{(m['ρ'] if m['ρ'] is not None else float('nan')):6.3f} "
                  f"{m['矩阵一致率@冻结线']['rate']:8.3f} "
                  f"{m['对外一致率@冻结线']['rate']:8.3f}")
        print("-" * 118)

    print()
    print("=== 靶组逐条（人工档 vs 产品档）===")
    for name, _g, _p in variants:
        for cn in ("现制", "γ=0.1"):
            m = results[(name, cn)]
            print(f"[{name} | {cn}]")
            for t in args.targets:
                d = m["明细"].get(t)
                if not d:
                    print(f"    {t:36s} （未出分/不在标注集）")
                    continue
                flag = "一致" if d["一致"] else (
                    "假升" if d["序差"] > 0 else "假杀")
                print(f"    {t:36s} 人工={d['人工档']:4s} 产品={d['产品档']:4s} "
                      f"分={d['分']:7.2f} C={d['覆盖度']:.4f} ⇒ {flag}")
        print()

    print("=== 假升 / 假杀名单（双口径）===")
    for name, _g, _p in variants:
        for cn in ("现制", "γ=0.1"):
            m = results[(name, cn)]
            print(f"[{name} | {cn}] 假升({len(m['假升'])}): {m['假升']}")
            print(f"[{name} | {cn}] 假杀({len(m['假杀'])}): {m['假杀']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
