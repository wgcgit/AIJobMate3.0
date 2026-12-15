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
import itertools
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
#: 🟢 **2026-12-15：留出集已扩到 81 组** ⇒ 默认件同步切过去 ✓✓（60 组那版留档不删）
HUMAN_PATH = os.path.join(LABELS_DIR, "holdout81_human.json")
REPORT_PATH = os.path.join(BACKEND, "exp", "holdout", "holdout81_eval.json")
#: **定稿格**冻结件（2026-12-15 定稿后重冻）✓✓ —— 存在就优先用它 ✓✓
FINAL_FREEZE_PATH = os.path.join(
    BACKEND, "exp", "holdout", "holdout60_product_scores_final.json")
#: **81 组定稿格冻结件**（扩样并入后重冻；原 60 组逐位一致 ⇒ 零漂移）✓✓ —— 存在就优先用它 ✓✓
FINAL_FREEZE_PATH_81 = os.path.join(
    BACKEND, "exp", "holdout", "holdout81_product_scores_final.json")

#: **判据先定死**（2026-12-14，随方案一起落盘；改判据须走主理人决策）✓✓
#:
#: ⚠️ **2026-12-15 定稿后的口径说明**（**阈值一个字没动** ✓ ✓）——
#: 判据的**产品侧**从「四件臂 + γ=0.1」换成了**定稿格（六件臂 + γ=0 + 护栏 0.40）** ✓✓
#: ⇒ 理由：产品本身换格了，判据若还判旧格，**判的就不是现在要上线的东西** ✓ ✗
#: ⇒ **阈值、下限、判定规则全部保持原样** ✓✓（改判据要走主理人决策 ✓ ✗）
#: ⇒ 新冻结件：`exp/holdout/holdout60_product_scores_final.json`
#:   （由 `exp/holdout_final_freeze.py` 生成；旧件留档不删）✓✓
#:
#: ⚠️ **为什么有分层判据** —— 本留出集**自然同族组 = 0**（语料耗尽）⇒
#: 它的档位分布与 50 组**不可比** ⇒ 汇总一致率受分布影响极大 ⇒
#: 除了汇总数，还必须看「**能不能区分档**」的两条子集判据 ✓✓
#: （50 组基线同口径：γ=0.1 冻结线 非兜底子集 24/29 = 0.828、不匹配召回 17/21 = 0.810）
CRITERIA = {
    # ---- 分层判据（**先定死**，人工标注回来之前就写死）✓✓ ----
    "分层": {
        "A:C≥0.60（档位一致率主判定 population）": {
            "整体一致率_下限": 0.75,
            # ⚠️ **2026-12-15 夜按授权（主理人睡窗委派「按推荐选项推进」）预落选项 A** ✓✓
            # ⇒ 排序项从「层 A 的 ρ」换成「层 A 的层内重排一致率」⇒ **阈值同数 0.70** ✓✓
            # ⇒ **旧口径（ρ）仍照报**（每个子集都报）⇒ 不藏、不换痕迹 ✓✓
            # ⇒ 口径定义（可实现、无歧义）：层 A 内**人工档不同**的组对里，
            #    产品分先后顺序与人工档先后顺序一致的比例；人工并列的对**不进分母**；
            #    **产品分并列时计 0.5**（与 τ-b 同款）✓✓
            # ⇒ 签字页：`docs/签字页-层A判据口径-20261215.md`（**待主理人追认签字**）✓✓
            "层内重排一致率_下限": 0.70,
            "说明": "这一层产品**对外出分档** ⇒ 档位线的语义在这里才真正生效；"
                    "判据以这一层为准，不被低覆盖度的层稀释。",
        },
        "B:0.40≤C<0.60（新护栏 0.40 的「不匹配可达性」population）": {
            "不匹配召回_下限": 0.70,
            "误升档数_上限": 0,
            "说明": "这一层在**现制护栏 0.60 下不出分档**，在新护栏 0.40 下**要出档**；"
                    "⇒ 检验的是「人工判不匹配时产品不许升档」"
                    "（误升档 = 人工=不匹配 但产品给了一般/良好/优秀）。",
        },
    },
    # ---- 全局判据 ----
    "整体一致率_下限": 0.75,
    "rho_下限": 0.70,
    "非兜底子集一致率_下限": 0.70,
    "不匹配召回_下限": 0.70,
    "纯盲子集占比_下限": 0.70,
    "cv折外一致率_下限": 0.70,
    "相对优势": "产品侧定稿线在「非兜底子集」上的一致率 ≥ 现制回校线",
    "判定规则": [
        "**主判定 = 层 A**（C≥0.60）：层 A 的整体一致率 ≥0.75 且 层内重排一致率 ≥0.70；",
        "**层 B**（0.40≤C<0.60）：不匹配召回 ≥0.70 且 **误升档数 = 0**；",
        "层 A + 层 B 全过 + 全局判据全过 ⇒ 通过 ⇒ 允许进入「档位开关」立项；",
        "只有**汇总整体一致率**不过（分层判据全过）⇒ 降级为「待复核」："
        "不许开开关，但要写明「分层判据全过、只有汇总一致率因分布漂移未达 0.75」；",
        "层内重排一致率 / 非兜底子集 / 不匹配召回 / 相对优势 / 层 B 误升档 任一不过 "
        "⇒ 不通过 ⇒ 定稿格不采纳；",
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
    # 留出名 → 宇宙普查名（分层抽样后重放产物里是普查名）✓✓
    alias: Dict[str, str] = {}
    if args.selection:
        sel = _read(args.selection)["selection"]
        alias = {it["name"]: it["census_name"] for it in sel}
    missing = [n for n in names if alias.get(n, n) not in groups]
    if missing:
        raise SystemExit(f"!! 重放产物缺 {len(missing)} 组：{missing[:5]}")
    groups = {n: groups[alias.get(n, n)] for n in names}

    frozen_lines = _fit_frozen_lines(args.baseline_reqs)
    thr_base = frozen_lines["现制·回校线"]
    thr_g01 = frozen_lines["γ=0.1"]["严格单调线"]

    rows = []
    for n in names:
        s_b, c_b = recompute(groups[n], _variant("现制（基线）"))
        s_g, c_g = recompute(groups[n], _variant("C γ=0.1", gamma=0.1))
        cov = c_b if c_b is not None else 0.0
        layer = ("A:C≥0.60" if cov >= 0.60
                 else ("B:0.40≤C<0.60" if cov >= 0.40 else "C:C<0.40"))
        rows.append({
            "name": n,
            "现制分": s_b, "现制覆盖度": c_b,
            "γ=0.1分": s_g,
            "现制档(回校线)": assign_band(s_b, thr_base) if s_b is not None else None,
            "γ=0.1档(冻结线)": assign_band(s_g, thr_g01) if s_g is not None else None,
            "出分(覆盖度≥0.6)": bool(c_b is not None and c_b >= 0.60),
            "出分(覆盖度≥0.4)": bool(c_b is not None and c_b >= 0.40),
            "层": layer,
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
    n_out40 = sum(1 for r in rows if r["出分(覆盖度≥0.4)"])
    print(f"冻结完成 ⇒ {FREEZE_PATH}")
    print(f"  {len(rows)} 组：出分（现制护栏 0.60）{n_out}/{len(rows)}"
          f"（50 组基线 17/50 = 34.0%）")
    print(f"  {len(rows)} 组：出分（新护栏 0.40）{n_out40}/{len(rows)}"
          f"（50 组基线 26/50 = 52.0%）")
    print(f"  分层：A {sum(1 for r in rows if r['层'].startswith('A'))} · "
          f"B {sum(1 for r in rows if r['层'].startswith('B'))} · "
          f"C {sum(1 for r in rows if r['层'].startswith('C'))}")
    print(f"  γ=0.1 冻结线 {thr_g01}")
    print(f"  现制回校线 {thr_base}")
    return 0


def _agree(scored: List[Tuple[str, float, int]], thr: Dict[str, float]) -> float:
    if not scored:
        return float("nan")
    hit = sum(1 for _, s, l in scored
              if BAND_LEVEL.get(assign_band(s, thr), -1) == l)
    return hit / len(scored)


def _pick_freeze() -> Tuple[str, Dict[str, Any]]:
    """选产品侧冻结件 ✓✓ —— **定稿件优先** ✓✓。

    ⚠️ 旧件（2026-12-14）冻结的是**四件臂 + γ=0.1 + 护栏 0.60** ⇒ 定稿后已过期 ✓ ✗
    ⇒ 人工盲标回来时**不许**拿旧件判当前产品 ✓ ✓。
    """
    if os.path.exists(FINAL_FREEZE_PATH_81):
        return FINAL_FREEZE_PATH_81, _read(FINAL_FREEZE_PATH_81)
    if os.path.exists(FINAL_FREEZE_PATH):
        return FINAL_FREEZE_PATH, _read(FINAL_FREEZE_PATH)
    return FREEZE_PATH, _read(FREEZE_PATH)


def _product_columns(prod: Dict[str, Dict[str, Any]]) -> Tuple[str, str]:
    """产品侧列名 ✓✓ —— 定稿件用「定稿分/定稿档(定稿线)」，旧件用「γ=0.1分/γ=0.1档(冻结线)」"""
    for n, r in prod.items():
        if "定稿分" in r:
            return "定稿分", "定稿档(定稿线)"
    return "γ=0.1分", "γ=0.1档(冻结线)"


def _reordering(xs: Sequence[float], ys: Sequence[float]) -> Dict[str, Any]:
    """**层内重排一致率**（层 A 排序项的新口径）✓✓

    * **可比对** = **人工档不同**的组对（并列的对没有先后可判 ⇒ 不进分母）✓✓
    * 顺序一致 ⇒ 记 1.0；**产品分并列** ⇒ 记 **0.5**（与 τ-b 同款口径，写死）✓✓
    * 人工并列的对 ⇒ 既不记对也不记错（**不进分母**）✓✓
    """
    pairs = comparable = correct = ties = 0
    for i, j in itertools.combinations(range(len(xs)), 2):
        pairs += 1
        if ys[i] == ys[j]:
            continue
        comparable += 1
        if xs[i] == xs[j]:
            ties += 1
            correct += 0.5
        elif (xs[i] > xs[j]) == (ys[i] > ys[j]):
            correct += 1.0
    return {
        "总对数": pairs,
        "可比对数": comparable,
        "可比占比": round(comparable / pairs, 4) if pairs else None,
        "重排一致率": round(correct / comparable, 4) if comparable else None,
        "重排一致率_原始": (correct / comparable) if comparable else None,
        "正确对数": correct,
        "产品并列对数": ties,
    }


def _wilson(k: float, n: int, z: float = 1.96) -> Optional[Tuple[float, float]]:
    """**Wilson 95% 置信区间**（比例）✓✓ —— 小样本/贴边时比正态近似稳 ✓✓

    ⇒ 用途：层 A 排序项的**区间**（不是只有点估计）⇒ 结论不能被当成「硬过/硬不过」✓✓
    ⇒ ⚠️ **不参与判据**（判据只看点估计，阈值一字未动）⇒ 这里只是**把话说全** ✓✓
    """
    if not n:
        return None
    p = k / n
    d = 1.0 + z * z / n
    c = p + z * z / (2 * n)
    hw = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5)
    return (max(0.0, (c - hw) / d), min(1.0, (c + hw) / d))


def cmd_eval(args: argparse.Namespace) -> int:
    if not os.path.exists(args.labels):
        raise SystemExit(
            f"!! 人工正本不存在：{args.labels}\n"
            f"   ⇒ 先合并两份标注提交："
            f"PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe "
            f"exp/merge_holdout_labels.py --a <A.md或.json> --b <B.md或.json> "
            f"--expect 81\n"
            f"   ⇒ 别拿旧件顶替（合并前评测会明确报缺，不会静默拿旧件）✓✓")
    if args.freeze_file:
        freeze_path, frozen = args.freeze_file, _read(args.freeze_file)
    else:
        freeze_path, frozen = _pick_freeze()
    labels = load_labels(args.labels)
    prod = {r["name"]: r for r in frozen["产品侧"]}
    names = [r["name"] for r in frozen["产品侧"]]
    pcol_s, pcol_b = _product_columns(prod)
    missing = [n for n in names if n not in labels]
    if missing:
        raise SystemExit(f"!! 人工正本缺 {len(missing)} 组：{missing[:5]} ⇒ 停下。")

    thr_base = frozen["冻结的档位线"]["现制·回校线"] if "冻结的档位线" in frozen \
        else dict(_read(os.path.join(LABELS_DIR, "band_thresholds.json"))["档位线"])
    if "定稿格" in frozen:
        thr_g01 = frozen["定稿格"]["档位线"]
    else:
        thr_g01 = frozen["冻结的档位线"]["γ=0.1·冻结线（50 组严格单调线）"]
    out_groups = [n for n in names if prod[n]["出分(覆盖度≥0.6)"]]
    blind = [n for n in names if not labels[n].get("seen_score")]

    def block(subset: List[str], tag: str) -> Dict[str, Any]:
        sb = [(n, prod[n]["现制分"], BAND_LEVEL[labels[n]["band"]])
              for n in subset if prod[n]["现制分"] is not None]
        sg = [(n, prod[n][pcol_s], BAND_LEVEL[labels[n]["band"]])
              for n in subset if prod[n][pcol_s] is not None]
        a_b = _agree(sb, thr_base)
        a_g = _agree(sg, thr_g01)
        r_b = spearman([s for _, s, _ in sb], [l for _, _, l in sb]) if len(sb) >= 3 else None
        r_g = spearman([s for _, s, _ in sg], [l for _, _, l in sg]) if len(sg) >= 3 else None
        # ---- 分层：非兜底子集（人工档 ≠ 不匹配）/ 不匹配召回 ----
        nm_b = [(n, prod[n]["现制分"], BAND_LEVEL[labels[n]["band"]])
                for n in subset if prod[n]["现制分"] is not None
                and labels[n]["band"] != "不匹配"]
        nm_g = [(n, prod[n][pcol_s], BAND_LEVEL[labels[n]["band"]])
                for n in subset if prod[n][pcol_s] is not None
                and labels[n]["band"] != "不匹配"]
        mm_b = [(n, prod[n]["现制分"], BAND_LEVEL[labels[n]["band"]])
                for n in subset if prod[n]["现制分"] is not None
                and labels[n]["band"] == "不匹配"]
        mm_g = [(n, prod[n][pcol_s], BAND_LEVEL[labels[n]["band"]])
                for n in subset if prod[n][pcol_s] is not None
                and labels[n]["band"] == "不匹配"]
        # 误升档 = 人工判「不匹配」，产品却给了 一般/良好/优秀 ✓✓
        up_g = sum(1 for n in subset
                   if prod[n][pcol_s] is not None
                   and labels[n]["band"] == "不匹配"
                   and prod[n][pcol_b] != "不匹配")
        up_b = sum(1 for n in subset
                   if prod[n]["现制分"] is not None
                   and labels[n]["band"] == "不匹配"
                   and prod[n]["现制档(回校线)"] != "不匹配")
        return {
            "子集": tag, "组数": len(subset),
            "现制回校线一致率": a_b, "产品线一致率": a_g,
            "Δ(产品线−现制)": (a_g - a_b),
            "现制rho": r_b, "产品线rho": r_g,
            # ---- 层内重排一致率（新排序口径；旧 ρ 仍照报）✓✓ ----
            "现制重排": _reordering([s for _, s, _ in sb], [l for _, _, l in sb]),
            "产品线重排": _reordering([s for _, s, _ in sg], [l for _, _, l in sg]),
            "非兜底子集组数": len(nm_g),
            "现制非兜底一致率": _agree(nm_b, thr_base),
            "产品线非兜底一致率": _agree(nm_g, thr_g01),
            "人工不匹配组数": len(mm_g),
            "现制不匹配召回": _agree(mm_b, thr_base),
            "产品线不匹配召回": _agree(mm_g, thr_g01),
            "现制误升档数": up_b, "产品线误升档数": up_g,
        }

    # ---- 分层（判据先定死）✓✓ ----
    layerA = [n for n in names if prod[n].get("层", "").startswith("A")]
    layerB = [n for n in names if prod[n].get("层", "").startswith("B")]
    layerC = [n for n in names if prod[n].get("层", "").startswith("C")]
    blocks = [
        block(names, f"矩阵口径 · 全部 {len(names)} 组"),
        block(out_groups, f"对外口径 · 出分组（现制护栏 0.60，{len(out_groups)} 组）"),
        block([n for n in names if prod[n].get("出分(覆盖度≥0.4)")],
              f"对外口径 · 出分组（新护栏 0.40，"
              f"{sum(1 for n in names if prod[n].get('出分(覆盖度≥0.4)'))} 组）"),
        block(blind, f"纯盲子集（seen_score=false，{len(blind)} 组）"),
        block(layerA, f"**层 A**（C≥0.60，档位一致率主判定，{len(layerA)} 组）"),
        block(layerB, f"**层 B**（0.40≤C<0.60，新护栏不匹配可达性，{len(layerB)} 组）"),
        block(layerC, f"层 C（C<0.40，仍不出分档，{len(layerC)} 组）"),
    ]
    bA = next(b for b in blocks if b["子集"].startswith("**层 A**"))
    bB = next(b for b in blocks if b["子集"].startswith("**层 B**"))
    main_b = blocks[0]

    # ---- 层 A 排序项的 **95% 区间**（Wilson）⇒ 把话说全，不改判据 ✓✓ ----
    _thr_rank = CRITERIA["分层"]["A:C≥0.60（档位一致率主判定 population）"]
    _n_cmp = bA["产品线重排"]["可比对数"]
    _ci = _wilson(bA["产品线重排"]["正确对数"], _n_cmp)
    _p = bA["产品线重排"]["重排一致率"]
    _跨线 = bool(_ci and _ci[0] < _thr_rank["层内重排一致率_下限"] <= _ci[1])
    _区间文案 = (f"95% 区间 [{_ci[0]:.4f}, {_ci[1]:.4f}]（Wilson，n={_n_cmp} 可比对）"
                 if _ci else "区间不可用（无可比对）")
    _硬度 = ("⚠️ **区间跨线 ⇒ 点估计过线但**不排除**不过线** ⇒ 结论只能写「达线、未坐实」"
             if _跨线 else "区间不跨线 ⇒ 结论较硬")

    # ---- 判据判定（先定死）✓✓ ----
    checks = [
        {"判据": "【层 A · 主判定】整体一致率（产品侧定稿线）≥ 0.75",
         "实测": bA["产品线一致率"],
         "通过": (bA["产品线一致率"] or 0)
                 >= CRITERIA["分层"]["A:C≥0.60（档位一致率主判定 population）"]
                 ["整体一致率_下限"],
         "硬判据": True},
        {"判据": "【层 A · 主判定】层内重排一致率（人工档不同的对里产品先后顺序对不对）≥ 0.70",
         "实测": bA["产品线重排"]["重排一致率"],
         "分母": f"可比对 {bA['产品线重排']['可比对数']} / 总对 "
                 f"{bA['产品线重排']['总对数']}（产品并列对 "
                 f"{bA['产品线重排']['产品并列对数']}）",
         "区间": _区间文案,
         "结论硬度": _硬度,
         "通过": (bA["产品线重排"]["重排一致率"] or 0)
                 >= CRITERIA["分层"]["A:C≥0.60（档位一致率主判定 population）"]
                 ["层内重排一致率_下限"],
         "硬判据": True},
        {"判据": "【层 A · 公示】排序相关系数 ρ（产品侧定稿线）—— 旧口径，只报不设闸",
         "实测": bA["产品线rho"],
         "通过": None,
         "硬判据": False},
        {"判据": "【层 B】「不匹配」召回（人工=不匹配 ⇒ 产品=不匹配）≥ 0.70",
         "实测": (bB["产品线不匹配召回"]
                  if bB["人工不匹配组数"] else "不适用（该层没有人工判「不匹配」的组）"),
         "分母": bB["人工不匹配组数"],
         # ⚠️ 分母为 0 ⇒ **判据不适用**（不是失败！）⇒ 真正的守门人是 (B2) 误升档数=0 ✓✓
         "通过": (bB["人工不匹配组数"] == 0
                  or (bB["产品线不匹配召回"] or 0)
                  >= CRITERIA["分层"]["B:0.40≤C<0.60（新护栏 0.40 的「不匹配可达性」population）"]
                  ["不匹配召回_下限"]),
         "硬判据": True},
        {"判据": "【层 B】无误升档（人工判不匹配却被产品升档的组数）= 0",
         "实测": bB["产品线误升档数"],
         "通过": (bB["产品线误升档数"] or 0)
                 <= CRITERIA["分层"]["B:0.40≤C<0.60（新护栏 0.40 的「不匹配可达性」population）"]
                 ["误升档数_上限"],
         "硬判据": True},
        {"判据": f"汇总整体一致率（产品侧定稿线，矩阵口径 {len(names)} 组）≥ 0.75（软判据）",
         "实测": main_b["产品线一致率"],
         "通过": (main_b["产品线一致率"] or 0) >= CRITERIA["整体一致率_下限"],
         "硬判据": False},
        {"判据": "非兜底子集一致率（人工档≠不匹配）≥ 0.70",
         "实测": main_b["产品线非兜底一致率"],
         "通过": (main_b["产品线非兜底一致率"] or 0)
                 >= CRITERIA["非兜底子集一致率_下限"],
         "硬判据": True},
        {"判据": "「不匹配」召回（全体口径）≥ 0.70",
         "实测": (main_b["产品线不匹配召回"]
                  if main_b["人工不匹配组数"] else "不适用（没有人工判「不匹配」的组）"),
         "分母": main_b["人工不匹配组数"],
         "通过": (main_b["人工不匹配组数"] == 0
                  or (main_b["产品线不匹配召回"] or 0)
                  >= CRITERIA["不匹配召回_下限"]),
         "硬判据": True},
        {"判据": "相对优势：产品侧非兜底一致率 ≥ 现制回校线",
         "实测": ((main_b["产品线非兜底一致率"] or 0)
                  - (main_b["现制非兜底一致率"] or 0)),
         "通过": ((main_b["产品线非兜底一致率"] or 0)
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
    # ---- 定稿件：CV 数**就在冻结件里**（50 组上按定稿格重算的）⇒ 优先用它 ✓✓
    ref = frozen.get("50 组基线上的参考数") or {}
    if isinstance(ref, dict) and ref.get("折外一致率_矩阵"):
        cv_oof = ref["折外一致率_矩阵"].get("mean")
    if cv_oof is None and os.path.exists(cv_path):
        cv = _read(cv_path)
        for row in cv.get("K折交叉验证", []):
            if row.get("id") == "C3":
                cv_oof = (row.get("折外一致率") or {}).get("mean")
    checks.append({
        "判据": "同族段证据：K 折 CV 折外一致率（产品侧严格线 C3）≥ 0.70",
        "实测": cv_oof,
        "通过": (cv_oof is not None and cv_oof >= CRITERIA["cv折外一致率_下限"]),
        "硬判据": True,
    })
    hard_ok = all(c["通过"] for c in checks if c["硬判据"])
    # ⚠️ 「公示」条目（通过 = None）**不参与**任何聚合 ✓✓
    overall_ok = all(c["通过"] for c in checks if c["通过"] is not None)
    blind_ok = next(c["通过"] for c in checks if "纯盲子集" in c["判据"])
    layered_ok = all(c["通过"] for c in checks
                      if c["判据"].startswith(("【层 A", "【层 B"))
                      and c["通过"] is not None)
    if overall_ok:
        verdict = "通过 ⇒ 允许进入「档位开关」立项"
    elif hard_ok and blind_ok:
        verdict = ("降级为「待复核」：分层判据全过，只有整体一致率因分布漂移未达 0.75 "
                   "⇒ 不许开开关")
    elif layered_ok and hard_ok and not blind_ok:
        verdict = "证据不足（纯盲子集占比不够）⇒ 需补标"
    else:
        verdict = "不通过 ⇒ 定稿格不采纳（降级为待复核），档位开关继续关"
    # ⚠️ **区间跨线 ⇒ 只加一句提醒，不改判据的通过/不通过** ✓✓
    # ⇒ （阈值与判定规则一字未动；这里只是把「这个结论有多硬」写出来）✓✓
    if _跨线:
        verdict += ("（⚠️ **层 A 排序项的 95% 区间跨线** ⇒ 结论只能写「达线、未坐实」"
                    "⇒ 建议扩样本后再开档位开关）")

    doc = {
        "冻结件": os.path.basename(freeze_path),
        "产品侧列": {"分": pcol_s, "档": pcol_b},
        "人工正本": os.path.basename(args.labels),
        "判据": CRITERIA,
        "层A排序项_区间": {
            "点估计": _p,
            "95%区间(Wilson)": (list(_ci) if _ci else None),
            "可比对数": _n_cmp,
            "阈值": _thr_rank["层内重排一致率_下限"],
            "区间是否跨线": _跨线,
            "结论硬度": _硬度,
            "说明": "⚠️ **区间只用于把话说全，不参与判据**（判据只看点估计、阈值一字未动）⇒"
                    "结论引用时必须连区间一起引 ⇒ 别把点估计当成硬结论 ✓✓",
        },
        "分块结果": blocks,
        "判据判定": checks,
        "总判定": verdict,
        "逐组明细": [
            {"name": n, "人工档": labels[n]["band"],
             "把握": labels[n].get("confidence"),
             "见过产品分": labels[n].get("seen_score"),
             "层": prod[n].get("层"),
             "现制分": prod[n]["现制分"], "现制档": prod[n]["现制档(回校线)"],
             "产品侧分": prod[n][pcol_s], "产品侧档": prod[n][pcol_b],
             "出分(覆盖度≥0.6)": prod[n]["出分(覆盖度≥0.6)"],
             "出分(覆盖度≥0.4)": prod[n].get("出分(覆盖度≥0.4)")}
            for n in names],
    }
    with open(getattr(args, "report", "") or REPORT_PATH, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=1)

    for b in blocks:
        print(f"\n【{b['子集']}】组数 {b['组数']}")
        print(f"  现制回校线一致率 {b['现制回校线一致率']:.4f} · "
              f"产品侧一致率 {b['产品线一致率']:.4f} · "
              f"Δ {b['Δ(产品线−现制)']:+.4f}")
        print(f"  ρ：现制 {b['现制rho']} · 产品侧 {b['产品线rho']}")
        print(f"  层内重排一致率：产品侧 {b['产品线重排']['重排一致率']} "
              f"（可比对 {b['产品线重排']['可比对数']}/{b['产品线重排']['总对数']}，"
              f"产品并列 {b['产品线重排']['产品并列对数']}）· "
              f"现制 {b['现制重排']['重排一致率']}")
        print(f"  非兜底子集（{b['非兜底子集组数']} 组）：现制 "
              f"{b['现制非兜底一致率']} · 产品侧 {b['产品线非兜底一致率']}")
        print(f"  「不匹配」召回（{b['人工不匹配组数']} 组）：现制 "
              f"{b['现制不匹配召回']} · 产品侧 {b['产品线不匹配召回']}")
        print(f"  误升档数：现制 {b['现制误升档数']} · 产品侧 {b['产品线误升档数']}")
    print("\n=== 判据判定（先定死）===")
    for c in checks:
        mark = "·" if c["通过"] is None else ("✓" if c["通过"] else "✗")
        extra = f"（{c['分母']}）" if c.get("分母") else ""
        print(f"  [{mark}] {c['判据']}{extra} ⇒ 实测 {c['实测']}")
        if c.get("区间"):
            print(f"      ├ {c['区间']}")
            print(f"      └ {c['结论硬度']}")
    print(f"\n总判定：{doc['总判定']}")
    print(f"落盘：{getattr(args, 'report', '') or REPORT_PATH}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="留出集复核：冻结产品侧 + 评估")
    ap.add_argument("--freeze", action="store_true")
    ap.add_argument("--eval", action="store_true")
    ap.add_argument("--reqs", default="", help="60 组重放产物绝对路径")
    ap.add_argument("--baseline-reqs", default="", help="50 组 post3 基线绝对路径")
    ap.add_argument("--manifest", default=os.path.join(
        BACKEND, "exp", "samples", "manifest_holdout60.json"))
    ap.add_argument("--selection", default="", help="选点映射 JSON（留出名→普查名）")
    ap.add_argument("--labels", default=HUMAN_PATH)
    ap.add_argument("--freeze-file", default="",
                    help="产品侧冻结件路径（默认取定稿件；扩样并入后用 holdout81 件）")
    ap.add_argument("--report", default="",
                    help="结论报告落盘路径（默认 holdout60_eval.json）")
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
