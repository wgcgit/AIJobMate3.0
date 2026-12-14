# -*- coding: utf-8 -*-
"""留出集复核 —— **先冻结产品侧，再等人工标注** ✓✓

## 为什么分两步 ✓ ✓

「0.820」是**在 50 组上拟合**出来的 ⇒ 它对外部的承诺能力，取决于
「**拿一条没参与拟合的线**去打**一批没参与拟合的组**」还能不能保住。
⇒ **产品侧必须先冻结** ✓✓：

* `--freeze`：把 60 组的**产品分/覆盖度/档位归属**与**要用的档位线**一次性写死
  （`exp/holdout/holdout60_product_scores.json`）⇒
  人工标注回来之后**不许再改产品侧、也不许重拟线** ✓✓；
* `--eval`：只读冻结文件 + 人工正本 ⇒ 算一致率/ρ 并**对照先定死的判据**给结论 ✓✓。

## 用法 ✓ ✓

```bash
cd backend
# ① 冻结产品侧（**必须在人工标注回来之前跑**）
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/holdout_eval.py --freeze \
  --reqs <60 组重放产物 aijm_caliber_reqs.json 的绝对路径> \
  --baseline-reqs <50 组 post3 基线 aijm_caliber_reqs.json 的绝对路径>

# ② 人工标注回来并合并后，评估
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/holdout_eval.py --eval
```

⚠️ 两个 `--reqs` 都**必须显式给绝对路径**（仓库内不写死盘符路径 ⇒ 不破仓库卫生测试）✓✓。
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

from anchor_metrics import (  # noqa: E402
    BAND_LEVEL, assign_band, fit_thresholds, load_labels, spearman,
)
from gamma_strict_ceiling import ceiling_strict  # noqa: E402
from scale_recal_experiment import (  # noqa: E402
    _variant, load_group_rows, recompute,
)

LABELS_DIR = os.path.join(BACKEND, "exp", "labels")
FREEZE_PATH = os.path.join(BACKEND, "exp", "holdout", "holdout60_product_scores.json")
HUMAN_PATH = os.path.join(LABELS_DIR, "holdout60_human.json")
REPORT_PATH = os.path.join(BACKEND, "exp", "holdout", "holdout60_eval.json")

#: **判据先定死**（2026-12-14，随方案一起落盘；改判据须走主理人决策）✓✓
#:
#: ⚠️ **为什么有分层判据** —— 本留出集**自然同族组 = 0**（语料耗尽）⇒
#: 它的档位分布与 50 组**不可比** ⇒ 汇总一致率受分布影响极大 ⇒
#: 除了汇总数，还必须看「**能不能区分档**」的两条子集判据 ✓✓
#: （50 组基线同口径：γ=0.1 冻结线 非兜底子集 24/29 = 0.828、不匹配召回 17/21 = 0.810）
CRITERIA = {
    "整体一致率_下限": 0.75,
    "rho_下限": 0.70,
    "非兜底子集一致率_下限": 0.70,
    "不匹配召回_下限": 0.70,
    "纯盲子集占比_下限": 0.70,
    "cv折外一致率_下限": 0.70,
    "相对优势": "γ=0.1 冻结线在「非兜底子集」上的一致率 ≥ 现制回校线",
    "判定规则": [
        "全过 ⇒ 通过 ⇒ 允许进入「档位开关」立项；",
        "仅「整体一致率」不过（其余全过）⇒ 降级为「待复核」：不许开开关，"
        "但要写明「分层判据全过、只有汇总一致率因分布漂移未达 0.75」；",
        "ρ / 非兜底子集 / 不匹配召回 / 相对优势 任一不过 ⇒ 不通过 ⇒ γ=0.1 不采纳；",
        "纯盲子集占比不过 ⇒ 结论降级为「证据不足」（不是通过、也不是否决）⇒ 需补标。",
    ],
}


def _read(path: str) -> Any:
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _fit_frozen_lines(baseline_reqs: str) -> Dict[str, Any]:
    """在 **50 组基线**上用同一把尺子拟合要冻结的档位线 ✓✓。

    - 现制回校线 = `exp/labels/band_thresholds.json` 的「档位线」（生产现行回校线）
    - γ=0.1 冻结线 = 在 50 组上拟合的**严格单调**线（= 0.820 那条线的口径）
    """
    groups = load_group_rows(baseline_reqs)
    labels = load_labels(os.path.join(LABELS_DIR, "anchor50_human.json"))
    manifest = _read(os.path.join(BACKEND, "exp", "samples", "manifest_anchor50.json"))
    names = [i["name"] for i in manifest["inputs"]
             if i["name"] in labels and i["name"] in groups]
    if len(names) != len(manifest["inputs"]):
        raise SystemExit(f"!! 基线 50 组没凑齐（{len(names)}）⇒ 停下。")
    out: Dict[str, Any] = {}
    for tag, spec in (("现制", _variant("现制（基线）")),
                      ("γ=0.1", _variant("C γ=0.1", gamma=0.1))):
        scored = []
        for n in names:
            s, _c = recompute(groups[n], spec)
            if s is None:
                continue
            scored.append((n, s, BAND_LEVEL[labels[n]["band"]]))
        _thr_f, ratio_f = fit_thresholds(scored)
        ratio_s, thr_s = ceiling_strict(scored)
        out[tag] = {"自由上限": ratio_f, "严格上限": ratio_s,
                    "严格单调线": thr_s, "自由最优线": _thr_f,
                    "rho": spearman([s for _, s, _ in scored],
                                    [l for _, _, l in scored])}
    thr_file = _read(os.path.join(LABELS_DIR, "band_thresholds.json"))
    out["现制·回校线"] = dict(thr_file["档位线"])
    out["现制·回校线·来源"] = "exp/labels/band_thresholds.json（档位线；"
    out["现制·回校线·来源"] += "该线当初拟合在**模型侧**标注上，非人工正本）"
    return out


def cmd_freeze(args: argparse.Namespace) -> int:
    groups = load_group_rows(args.reqs)
    manifest = _read(args.manifest)
    names = [i["name"] for i in manifest["inputs"]]
    missing = [n for n in names if n not in groups]
    if missing:
        raise SystemExit(f"!! 重放产物缺 {len(missing)} 组：{missing[:5]}")

    frozen_lines = _fit_frozen_lines(args.baseline_reqs)
    thr_base = frozen_lines["现制·回校线"]
    thr_g01 = frozen_lines["γ=0.1"]["严格单调线"]

    rows = []
    for n in names:
        s_b, c_b = recompute(groups[n], _variant("现制（基线）"))
        s_g, c_g = recompute(groups[n], _variant("C γ=0.1", gamma=0.1))
        rows.append({
            "name": n,
            "现制分": s_b, "现制覆盖度": c_b,
            "γ=0.1分": s_g,
            "现制档(回校线)": assign_band(s_b, thr_base) if s_b is not None else None,
            "γ=0.1档(冻结线)": assign_band(s_g, thr_g01) if s_g is not None else None,
            "出分(覆盖度≥0.6)": bool(c_b is not None and c_b >= 0.60),
        })

    doc = {
        "说明": "**留出集 60 组的产品侧冻结件** —— 人工标注回来之前算好并写死；"
                "此后**不许改产品分、不许重拟档位线** ⇒ 复核结论不可事后调参。",
        "抽样种子": manifest.get("seed"),
        "组数": len(rows),
        "冻结的档位线": {
            "现制·回校线": thr_base,
            "γ=0.1·冻结线（50 组严格单调线）": thr_g01,
            "现制·生产默认线": {"优秀": 80.0, "良好": 60.0, "一般": 40.0},
        },
        "50 组基线上的参考数": {k: v for k, v in frozen_lines.items()
                              if isinstance(v, dict)},
        "判据（先定死）": CRITERIA,
        "产品侧": rows,
    }
    os.makedirs(os.path.dirname(FREEZE_PATH), exist_ok=True)
    with open(FREEZE_PATH, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=1)

    n_out = sum(1 for r in rows if r["出分(覆盖度≥0.6)"])
    print(f"冻结完成 ⇒ {FREEZE_PATH}")
    print(f"  60 组：出分（覆盖度≥0.6）{n_out}/{len(rows)}"
          f"（50 组基线为 17/50 = 34.0%）")
    print(f"  γ=0.1 冻结线 {thr_g01}")
    print(f"  现制回校线 {thr_base}")
    return 0


def _agree(scored: List[Tuple[str, float, int]], thr: Dict[str, float]) -> float:
    if not scored:
        return float("nan")
    hit = sum(1 for _, s, l in scored
              if BAND_LEVEL.get(assign_band(s, thr), -1) == l)
    return hit / len(scored)


def cmd_eval(args: argparse.Namespace) -> int:
    frozen = _read(FREEZE_PATH)
    labels = load_labels(args.labels)
    prod = {r["name"]: r for r in frozen["产品侧"]}
    names = [r["name"] for r in frozen["产品侧"]]
    missing = [n for n in names if n not in labels]
    if missing:
        raise SystemExit(f"!! 人工正本缺 {len(missing)} 组：{missing[:5]} ⇒ 停下。")

    thr_base = frozen["冻结的档位线"]["现制·回校线"]
    thr_g01 = frozen["冻结的档位线"]["γ=0.1·冻结线（50 组严格单调线）"]
    out_groups = [n for n in names if prod[n]["出分(覆盖度≥0.6)"]]
    blind = [n for n in names if not labels[n].get("seen_score")]

    def block(subset: List[str], tag: str) -> Dict[str, Any]:
        sb = [(n, prod[n]["现制分"], BAND_LEVEL[labels[n]["band"]])
              for n in subset if prod[n]["现制分"] is not None]
        sg = [(n, prod[n]["γ=0.1分"], BAND_LEVEL[labels[n]["band"]])
              for n in subset if prod[n]["γ=0.1分"] is not None]
        a_b = _agree(sb, thr_base)
        a_g = _agree(sg, thr_g01)
        r_b = spearman([s for _, s, _ in sb], [l for _, _, l in sb]) if len(sb) >= 3 else None
        r_g = spearman([s for _, s, _ in sg], [l for _, _, l in sg]) if len(sg) >= 3 else None
        # ---- 分层：非兜底子集（人工档 ≠ 不匹配）/ 不匹配召回 ----
        nm_b = [(n, prod[n]["现制分"], BAND_LEVEL[labels[n]["band"]])
                for n in subset if prod[n]["现制分"] is not None
                and labels[n]["band"] != "不匹配"]
        nm_g = [(n, prod[n]["γ=0.1分"], BAND_LEVEL[labels[n]["band"]])
                for n in subset if prod[n]["γ=0.1分"] is not None
                and labels[n]["band"] != "不匹配"]
        mm_b = [(n, prod[n]["现制分"], BAND_LEVEL[labels[n]["band"]])
                for n in subset if prod[n]["现制分"] is not None
                and labels[n]["band"] == "不匹配"]
        mm_g = [(n, prod[n]["γ=0.1分"], BAND_LEVEL[labels[n]["band"]])
                for n in subset if prod[n]["γ=0.1分"] is not None
                and labels[n]["band"] == "不匹配"]
        return {
            "子集": tag, "组数": len(subset),
            "现制回校线一致率": a_b, "γ=0.1冻结线一致率": a_g,
            "Δ(γ0.1−现制)": (a_g - a_b),
            "现制rho": r_b, "γ=0.1rho": r_g,
            "非兜底子集组数": len(nm_g),
            "现制非兜底一致率": _agree(nm_b, thr_base),
            "γ=0.1非兜底一致率": _agree(nm_g, thr_g01),
            "人工不匹配组数": len(mm_g),
            "现制不匹配召回": _agree(mm_b, thr_base),
            "γ=0.1不匹配召回": _agree(mm_g, thr_g01),
        }

    blocks = [
        block(names, "矩阵口径 · 全部 60 组"),
        block(out_groups, f"对外口径 · 出分组（{len(out_groups)} 组）"),
        block(blind, f"纯盲子集（seen_score=false，{len(blind)} 组）"),
    ]
    main_b = blocks[0]

    # ---- 判据判定（先定死）✓✓ ----
    checks = [
        {"判据": "整体一致率（γ=0.1 冻结线，矩阵口径 60 组）≥ 0.75",
         "实测": main_b["γ=0.1冻结线一致率"],
         "通过": (main_b["γ=0.1冻结线一致率"] or 0) >= CRITERIA["整体一致率_下限"],
         "硬判据": False},
        {"判据": "排序相关系数 ρ（γ=0.1）≥ 0.70",
         "实测": main_b["γ=0.1rho"],
         "通过": (main_b["γ=0.1rho"] or 0) >= CRITERIA["rho_下限"],
         "硬判据": True},
        {"判据": "非兜底子集一致率（人工档≠不匹配）≥ 0.70",
         "实测": main_b["γ=0.1非兜底一致率"],
         "通过": (main_b["γ=0.1非兜底一致率"] or 0)
                 >= CRITERIA["非兜底子集一致率_下限"],
         "硬判据": True},
        {"判据": "「不匹配」召回（人工=不匹配 ⇒ 产品=不匹配）≥ 0.70",
         "实测": main_b["γ=0.1不匹配召回"],
         "通过": (main_b["γ=0.1不匹配召回"] or 0)
                 >= CRITERIA["不匹配召回_下限"],
         "硬判据": True},
        {"判据": "相对优势：γ=0.1 非兜底一致率 ≥ 现制回校线",
         "实测": ((main_b["γ=0.1非兜底一致率"] or 0)
                  - (main_b["现制非兜底一致率"] or 0)),
         "通过": ((main_b["γ=0.1非兜底一致率"] or 0)
                  >= (main_b["现制非兜底一致率"] or 0)),
         "硬判据": True},
        {"判据": "纯盲子集占比（seen_score=false）≥ 0.70",
         "实测": (len(blind) / len(names)) if names else 0,
         "通过": (len(blind) / len(names) if names else 0)
                 >= CRITERIA["纯盲子集占比_下限"],
         "硬判据": True},
    ]
    # 判据 (e)：同族段的证据来自腿 1（K 折 CV 折外一致率）⇒ 读 CV 报告
    cv_path = os.path.join(BACKEND, "exp", "holdout", "cv_bootstrap_report.json")
    cv_oof = None
    if os.path.exists(cv_path):
        cv = _read(cv_path)
        for row in cv.get("K折交叉验证", []):
            if row.get("id") == "C3":
                cv_oof = (row.get("折外一致率") or {}).get("mean")
    checks.append({
        "判据": "同族段证据：K 折 CV 折外一致率（γ=0.1 严格线 C3）≥ 0.70",
        "实测": cv_oof,
        "通过": (cv_oof is not None and cv_oof >= CRITERIA["cv折外一致率_下限"]),
        "硬判据": True,
    })
    hard_ok = all(c["通过"] for c in checks if c["硬判据"])
    overall_ok = all(c["通过"] for c in checks)
    blind_ok = next(c["通过"] for c in checks if "纯盲子集" in c["判据"])
    if overall_ok:
        verdict = "通过 ⇒ 允许进入「档位开关」立项"
    elif hard_ok and blind_ok:
        verdict = ("降级为「待复核」：分层判据全过，只有整体一致率因分布漂移未达 0.75 "
                   "⇒ 不许开开关")
    elif hard_ok and not blind_ok:
        verdict = "证据不足（纯盲子集占比不够）⇒ 需补标"
    else:
        verdict = "不通过 ⇒ γ=0.1 不采纳（降级为待复核），档位开关继续关"

    doc = {
        "冻结件": os.path.basename(FREEZE_PATH),
        "人工正本": os.path.basename(args.labels),
        "判据": CRITERIA,
        "分块结果": blocks,
        "判据判定": checks,
        "总判定": verdict,
        "逐组明细": [
            {"name": n, "人工档": labels[n]["band"],
             "把握": labels[n].get("confidence"),
             "见过产品分": labels[n].get("seen_score"),
             "现制分": prod[n]["现制分"], "现制档": prod[n]["现制档(回校线)"],
             "γ=0.1分": prod[n]["γ=0.1分"], "γ=0.1档": prod[n]["γ=0.1档(冻结线)"],
             "出分": prod[n]["出分(覆盖度≥0.6)"]}
            for n in names],
    }
    with open(REPORT_PATH, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=1)

    for b in blocks:
        print(f"\n【{b['子集']}】组数 {b['组数']}")
        print(f"  现制回校线一致率 {b['现制回校线一致率']:.4f} · "
              f"γ=0.1 冻结线一致率 {b['γ=0.1冻结线一致率']:.4f} · "
              f"Δ {b['Δ(γ0.1−现制)']:+.4f}")
        print(f"  ρ：现制 {b['现制rho']} · γ=0.1 {b['γ=0.1rho']}")
        print(f"  非兜底子集（{b['非兜底子集组数']} 组）：现制 "
              f"{b['现制非兜底一致率']} · γ=0.1 {b['γ=0.1非兜底一致率']}")
        print(f"  「不匹配」召回（{b['人工不匹配组数']} 组）：现制 "
              f"{b['现制不匹配召回']} · γ=0.1 {b['γ=0.1不匹配召回']}")
    print("\n=== 判据判定（先定死）===")
    for c in checks:
        print(f"  [{'✓' if c['通过'] else '✗'}] {c['判据']} ⇒ 实测 {c['实测']}")
    print(f"\n总判定：{doc['总判定']}")
    print(f"落盘：{REPORT_PATH}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="留出集复核：冻结产品侧 + 评估")
    ap.add_argument("--freeze", action="store_true")
    ap.add_argument("--eval", action="store_true")
    ap.add_argument("--reqs", default="", help="60 组重放产物绝对路径")
    ap.add_argument("--baseline-reqs", default="", help="50 组 post3 基线绝对路径")
    ap.add_argument("--manifest", default=os.path.join(
        BACKEND, "exp", "samples", "manifest_holdout60.json"))
    ap.add_argument("--labels", default=HUMAN_PATH)
    args = ap.parse_args()
    if args.freeze:
        if not args.reqs or not args.baseline_reqs:
            raise SystemExit("--freeze 需要 --reqs 与 --baseline-reqs 两个绝对路径")
        return cmd_freeze(args)
    if args.eval:
        return cmd_eval(args)
    ap.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
