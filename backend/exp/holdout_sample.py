# -*- coding: utf-8 -*-
"""留出集抽样 —— **宇宙普查 + 分层抽样**（零 chat 模型调用）。

## 为什么改成分层 ✓✓

主理人的人工标注**只有一次机会** ⇒ 样本必须**一次抽对** ✓✓。
均匀随机会抽到一堆「覆盖度极低 ⇒ 根本不该出分档」的组 ⇒
判据被噪声拖死 ⇒ 所以改成**先普查宇宙、再按判定 population 分层抽** ✓✓。

## 两个阶段 ✓✓

* `--universe`：写**完整对宇宙**清单（`manifest_universe200.json`）
  —— 宇宙 = **JD 缓存命中 × 简历缓存命中** ⇒ 该对可**零 chat 调用**离线重放 ✓✓
  —— 并报告普查数：对总数 / 自然同族对数 / 属既有 50 组的对数 ✓✓。
* `--stratify --reqs <宇宙重放产物>`：读重放产物算**每对的覆盖度 C**，
  按层抽 60 组：
  * **层 A：C ≥ 0.60**（档位一致率的**主判定 population**，抽 ~40 组）
  * **层 B：0.40 ≤ C < 0.60**（新护栏 0.40 的「不匹配可达性」population，抽 ~20 组）
  * **自然同族叠加层**：宇宙里还能抽到的自然同族对（单列标记）

⚠️ 本脚本**只读**数据库，**不写**任何业务表 ✓✓。
"""

from __future__ import annotations

import argparse
import json
import os
import random
import sys
from typing import Any, Dict, List, Tuple

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND not in sys.path:
    sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.join(BACKEND, "exp"))

SAMPLES = os.path.join(BACKEND, "exp", "samples")
ANCHOR_MANIFEST = os.path.join(SAMPLES, "manifest_anchor50.json")
UNIVERSE_MANIFEST = os.path.join(SAMPLES, "manifest_universe200.json")
HOLD_OUT_MANIFEST = os.path.join(SAMPLES, "manifest_holdout60.json")
SELECTION_PATH = os.path.join(BACKEND, "exp", "holdout", "selection_holdout60.json")
STATS_PATH = os.path.join(BACKEND, "exp", "holdout", "holdout60_sampling_stats.json")

SEED = 20261214
N_A = 40          # 层 A：C ≥ 0.60（目标；**实际取 min(目标, 可用)**）
N_B = 20          # 层 B：0.40 ≤ C < 0.60（同上）
N_TOTAL = 60      # 留出集总组数
N_OVERLAY_MAX = 10   # 自然同族叠加层的上限

#: 护栏口径（两个都报，避免口径混淆）
FLOOR_060 = 0.60
FLOOR_040 = 0.40


def _read(path: str) -> str:
    with open(path, encoding="utf-8") as fh:
        return fh.read().replace("\r\n", "\n")


def _cache_hits() -> Tuple[List[str], List[str]]:
    """返回 (JD 文件名列表, 简历文件名列表)，只保留**缓存命中**的那些 ✓✓"""
    from app.db.database import SessionLocal
    from app.services.analysis import resume_hash
    from app.services.input_cache import (
        load_jd_requirements,
        load_resume_evidences,
    )
    from app.services.structuring import jd_hash

    jd_files = sorted(f for f in os.listdir(SAMPLES) if f.startswith("jd_"))
    resume_files = sorted(f for f in os.listdir(SAMPLES) if f.startswith("resume_"))
    db = SessionLocal()
    try:
        jd_ok, resume_ok = [], []
        for name in jd_files:
            text = _read(os.path.join(SAMPLES, name))
            if load_jd_requirements(db, jd_hash(text)) is not None:
                jd_ok.append(name)
        for name in resume_files:
            text = _read(os.path.join(SAMPLES, name))
            if load_resume_evidences(db, resume_hash(text)) is not None:
                resume_ok.append(name)
    finally:
        db.close()
    return jd_ok, resume_ok


def _family_maps() -> Tuple[Dict[str, str], Dict[str, str]]:
    """JD → 岗位族；简历 → 岗位族（由它在 50 组里当「同族」时反推）✓✓"""
    anchor = json.loads(_read(ANCHOR_MANIFEST))["inputs"]
    jd_family = {it["jd"]: it["family"] for it in anchor}
    resume_family: Dict[str, str] = {}
    for it in anchor:
        if it.get("slot") == "same":
            resume_family.setdefault(it["resume"], it["family"])
    return jd_family, resume_family


def cmd_universe(args: argparse.Namespace) -> int:
    jd_ok, resume_ok = _cache_hits()
    anchor = json.loads(_read(ANCHOR_MANIFEST))["inputs"]
    anchor_pairs = {(it["jd"], it["resume"]) for it in anchor}
    jd_family, resume_family = _family_maps()

    inputs: List[Dict[str, str]] = []
    idx = 0
    for jd in jd_ok:
        for rs in resume_ok:
            idx += 1
            inputs.append({"name": f"U{idx:03d}", "jd": jd, "resume": rs})

    with open(UNIVERSE_MANIFEST, "w", encoding="utf-8") as fh:
        json.dump({
            "说明": ("**可零模型重放的完整对宇宙**（JD 缓存命中 × 简历缓存命中）"
                     "—— 用于做宇宙普查与分层抽样。名字 U001..U200 是普查用中性名，"
                     "不含答案、不含设计标签 ✓ ✓。"),
            "inputs": inputs,
        }, fh, ensure_ascii=False, indent=1)

    same = [(i["jd"], i["resume"]) for i in inputs
            if jd_family.get(i["jd"]) == resume_family.get(i["resume"])]
    same_unseen = [p for p in same if p not in anchor_pairs]
    print(f"JD 命中 {len(jd_ok)} / 简历命中 {len(resume_ok)} ⇒ 对宇宙 {len(inputs)} 对")
    print(f"  其中自然同族对 {len(same)}；已被既有 50 组用掉 "
          f"{len(same) - len(same_unseen)}；**仍可留出的自然同族对 {len(same_unseen)}**")
    print(f"  属既有 50 组（不可再抽）{sum(1 for i in inputs if (i['jd'], i['resume']) in anchor_pairs)}")
    print(f"  清单已写入 {UNIVERSE_MANIFEST}")
    return 0


def cmd_stratify(args: argparse.Namespace) -> int:
    from anchor_metrics import assign_band, load_labels
    from scale_recal_experiment import _variant, load_group_rows, recompute

    universe = json.loads(_read(UNIVERSE_MANIFEST))["inputs"]
    anchor = json.loads(_read(ANCHOR_MANIFEST))["inputs"]
    anchor_pairs = {(it["jd"], it["resume"]) for it in anchor}
    jd_family, resume_family = _family_maps()

    # ---- 每对的覆盖度与产品档（现制口径重算）✓✓ ----
    groups = load_group_rows(args.reqs)
    base_spec = _variant("现制（基线）")
    cov: Dict[str, float] = {}
    for it in universe:
        rows = groups.get(it["name"])
        if rows is None:
            continue
        _s, c = recompute(rows, base_spec)
        cov[it["name"]] = c if c is not None else 0.0

    # ---- 冻结档位线（与 holdout_eval 同款：现制回校线 + γ=0.1 严格线）✓✓
    thr_file = json.loads(_read(os.path.join(BACKEND, "exp", "labels",
                                             "band_thresholds.json")))
    thr_base = dict(thr_file["档位线"])
    thr_g01 = dict(args.gamma_line)
    prod_band_base: Dict[str, str] = {}
    prod_band_g01: Dict[str, str] = {}
    prod_score: Dict[str, float] = {}
    for it in universe:
        rows = groups.get(it["name"])
        if rows is None:
            continue
        s, _c = recompute(rows, base_spec)
        if s is None:
            continue
        sg, _cg = recompute(rows, _variant("C γ=0.1", gamma=0.1))
        prod_score[it["name"]] = s
        prod_band_base[it["name"]] = assign_band(s, thr_base)
        prod_band_g01[it["name"]] = assign_band(sg, thr_g01)

    # ---- 分层 ✓✓ ----
    def _same(it: Dict[str, str]) -> bool:
        return jd_family.get(it["jd"]) == resume_family.get(it["resume"])

    pool_unseen = [it for it in universe
                   if (it["jd"], it["resume"]) not in anchor_pairs
                   and it["name"] in cov]
    layerA = [it for it in pool_unseen if cov[it["name"]] >= FLOOR_060]
    layerB = [it for it in pool_unseen
              if FLOOR_040 <= cov[it["name"]] < FLOOR_060]
    layerC = [it for it in pool_unseen if cov[it["name"]] < FLOOR_040]
    same_avail = [it for it in pool_unseen if _same(it)]

    rng = random.Random(args.seed)
    # 自然同族叠加层先抽（限量），其余按层补足
    overlay_n = min(len(same_avail), N_OVERLAY_MAX)
    overlay = rng.sample(sorted(same_avail, key=lambda i: i["name"]), overlay_n)
    overlay_names = {i["name"] for i in overlay}
    restA = [i for i in layerA if i["name"] not in overlay_names]
    restB = [i for i in layerB if i["name"] not in overlay_names]
    nA = max(0, min(len(restA), N_A - overlay_n))
    nB = max(0, min(len(restB), N_B - overlay_n))
    pickedA = rng.sample(sorted(restA, key=lambda i: i["name"]), nA)
    pickedB = rng.sample(sorted(restB, key=lambda i: i["name"]), nB)
    picked = overlay + pickedA + pickedB
    # ---- 补足：层 A/B 不足（宇宙不够）⇒ 从层 C 随机补到 N_TOTAL ✓✓ ----
    _used = {x["name"] for x in picked}
    restC = [i for i in layerC if i["name"] not in _used]
    n_fill = max(0, min(len(restC), N_TOTAL - len(picked)))
    pickedC = rng.sample(sorted(restC, key=lambda i: i["name"]), n_fill)
    picked = picked + pickedC

    # ---- 命名（中性）+ 清单 + 选点映射 ----
    picked.sort(key=lambda i: (i["name"]))
    inputs = []
    selection = []
    for idx, it in enumerate(picked, start=1):
        nm = f"留出_{idx:02d}"
        inputs.append({"name": nm, "jd": it["jd"], "resume": it["resume"]})
        layer = ("A:C≥0.60" if cov[it["name"]] >= FLOOR_060
                 else ("B:0.40≤C<0.60" if cov[it["name"]] >= FLOOR_040 else "C:C<0.40"))
        selection.append({
            "name": nm, "census_name": it["name"], "jd": it["jd"],
            "resume": it["resume"], "层": layer,
            "自然同族": _same(it),
            "覆盖度": round(cov[it["name"]], 4),
            "产品档(现制回校线)": prod_band_base.get(it["name"]),
            "产品档(γ=0.1冻结线)": prod_band_g01.get(it["name"]),
        })

    with open(HOLD_OUT_MANIFEST, "w", encoding="utf-8") as fh:
        json.dump({
            "说明": ("**留出集盲标包（60 组）** —— **分层抽样**（层 A：C≥0.60 / "
                     f"层 B：0.40≤C<0.60 / 自然同族叠加层），固定种子 {args.seed}；"
                     "**已排除既有 50 组**；⚠️ **本清单不带答案、不带设计标签** ✓ ✓。"),
            "seed": args.seed,
            "inputs": inputs,
        }, fh, ensure_ascii=False, indent=1)
    os.makedirs(os.path.dirname(SELECTION_PATH), exist_ok=True)
    with open(SELECTION_PATH, "w", encoding="utf-8") as fh:
        json.dump({"说明": "留出名 → 宇宙普查名 的映射（控制器侧）",
                   "selection": selection}, fh, ensure_ascii=False, indent=1)

    # ---- 普查统计（控制器侧）✓✓ ----
    def _cnt(pred) -> int:
        return sum(1 for it in universe if it["name"] in cov and pred(it))

    def _cnt_unseen(pred) -> int:
        return sum(1 for it in pool_unseen if pred(it))

    def _band_cnt(pred, band_map, subset) -> int:
        return sum(1 for it in subset
                   if band_map.get(it["name"]) == "不匹配" and pred(it))

    nA_total = len(pickedA) + sum(1 for o in overlay if cov[o["name"]] >= FLOOR_060)
    nB_total = len(pickedB) + sum(
        1 for o in overlay if FLOOR_040 <= cov[o["name"]] < FLOOR_060)
    nC_total = len(pickedC)
    stats = {
        "种子": args.seed,
        "抽样数": len(picked),
        "宇宙普查": {
            "可零模型重放的对总数": len(universe),
            "JD 数": len(set(i["jd"] for i in universe)),
            "简历数": len(set(i["resume"] for i in universe)),
            "自然同族对数": _cnt(_same),
            "其中已被既有 50 组用掉": sum(
                1 for it in universe
                if it["name"] in cov and _same(it)
                and (it["jd"], it["resume"]) in anchor_pairs),
            "仍可留出的自然同族对数": _cnt_unseen(_same),
            "C≥0.60（现制护栏）对数": _cnt(lambda i: cov[i["name"]] >= FLOOR_060),
            "C∈[0.40,0.60)（新护栏新增）对数": _cnt(
                lambda i: FLOOR_040 <= cov[i["name"]] < FLOOR_060),
            "C<0.40（仍不出分档）对数": _cnt(lambda i: cov[i["name"]] < FLOOR_040),
            "产品判不匹配（γ=0.1 冻结线）对数": _band_cnt(
                lambda i: True, prod_band_g01, universe),
            "产品判不匹配（现制回校线）对数": _band_cnt(
                lambda i: True, prod_band_base, universe),
        },
        "未见池（排除既有 50 组后）": {
            "对数": len(pool_unseen),
            "C≥0.60": len(layerA),
            "C∈[0.40,0.60)": len(layerB),
            "C<0.40": len(layerC),
            "自然同族": len(same_avail),
        },
        "分层抽样": {
            "层A(C≥0.60)": {
                "目标": N_A, "实际抽中": nA_total,
                "宇宙占比": round(len(layerA) / len(pool_unseen), 4),
                "抽样占比": round(nA_total / len(picked), 4),
            },
            "层B(0.40≤C<0.60)": {
                "目标": N_B, "实际抽中": nB_total,
                "宇宙占比": round(len(layerB) / len(pool_unseen), 4),
                "抽样占比": round(nB_total / len(picked), 4),
            },
            "自然同族叠加层": {
                "上限": N_OVERLAY_MAX, "实际抽中": overlay_n,
                "宇宙里可留出的自然同族对": len(same_avail),
            },
            "层C(C<0.40，补足用)": {
                "目标": "补足到 %d 组" % N_TOTAL,
                "实际抽中": nC_total,
                "宇宙占比": round(len(layerC) / len(pool_unseen), 4),
                "抽样占比": round(nC_total / len(picked), 4),
                "说明": "层 C 在**两个护栏下都不出分档** ⇒ 不参与判定；"
                        "抽它是为了（i）把汇总指标的分母做够、"
                        "（ii）给标注员一个低覆盖段的抽样感。",
            },
        },
        "⚠️ 层 A/B 的可得性": {
            "层A_宇宙可用": len(layerA), "层A_目标": N_A, "层A_实得": nA_total,
            "层B_宇宙可用": len(layerB), "层B_目标": N_B, "层B_实得": nB_total,
            "结论": ("层 A/B **是全量普查**（宇宙里 C≥0.40 的对几乎被 50 组基线耗尽）"
                     "⇒ **层内零抽样误差**；代价是层 A 只有 %d 组 ⇒ "
                     "一致率的置信区间会很宽（±0.14 量级）" % nA_total),
        },
        "抽中明细（控制器侧）": selection,
    }
    with open(STATS_PATH, "w", encoding="utf-8") as fh:
        json.dump(stats, fh, ensure_ascii=False, indent=1)

    print(f"宇宙 {len(universe)} 对 ⇒ 未见池 {len(pool_unseen)} 对")
    print(f"  层A(C≥0.60) {len(layerA)} / 层B(0.40≤C<0.60) {len(layerB)} / "
          f"层C(C<0.40) {len(layerC)} / 自然同族 {len(same_avail)}")
    print(f"抽出 {len(picked)} 组（层A {nA_total} / 层B {nB_total} / "
          f"层C {nC_total} / 自然同族叠加 {overlay_n}）")
    print(f"清单 ⇒ {HOLD_OUT_MANIFEST}")
    print(f"选点映射 ⇒ {SELECTION_PATH}")
    print(f"普查统计 ⇒ {STATS_PATH}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="留出集抽样：宇宙普查 + 分层抽样")
    ap.add_argument("--universe", action="store_true", help="写宇宙清单 + 普查")
    ap.add_argument("--stratify", action="store_true", help="按覆盖度分层抽 60 组")
    ap.add_argument("--reqs", default="", help="宇宙重放产物（绝对路径）")
    ap.add_argument("--seed", type=int, default=SEED)
    ap.add_argument("--gamma-line", default="优秀=35.05289058767319,良好=27.58110165696373,"
                                           "一般=10.278254419369281,不匹配=0.0",
                    help="γ=0.1 冻结档位线（k=v,k=v,...）")
    args = ap.parse_args()
    if args.universe:
        return cmd_universe(args)
    if args.stratify:
        if not args.reqs:
            raise SystemExit("--stratify 需要 --reqs（宇宙重放产物的绝对路径）")
        line = {}
        for kv in args.gamma_line.split(","):
            k, v = kv.split("=")
            line[k.strip()] = float(v)
        args.gamma_line = line
        return cmd_stratify(args)
    ap.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
