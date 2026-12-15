"""扩样取样 —— 算「未用组合池」的分层构成并按层挑组 ✓✓

用途（立项卡 J 的执行段）：
  留出集 60 组 + 锚定集 50 组已用掉 110 对（JD×简历组合）⇒ 宇宙 200 对里**还剩 90 对没用过**；
  这 90 对的**产品侧已在 universe200 的重放产物里** ⇒ ⇒ **算分层 = 零 chat、零重放** ✓✓
  ⇒ 本脚本只做「读已有产物 → 算覆盖度 → 按层挑」⇒ **不调模型、不写 DB、不改产品** ✓✓

口径：
  - 覆盖度 C = `scale_recal_experiment.recompute` 的第二返回值（**与 γ 无关** ⇒ 现制权重与定稿格同值）✓✓
  - 层：A = C ≥ 0.60 · B = 0.40 ≤ C < 0.60 · C = C < 0.40（与 `holdout_sample.py` 同一套 FLOOR）✓✓

用法：
    PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/expand_sample.py \
        --reqs "<universe200 重放产物>/aijm_caliber_reqs.json" \
        [--out-manifest exp/samples/manifest_expand.json] [--n-a 12] [--n-b 4] [--seed 20261215]
"""

from __future__ import annotations

import argparse
import json
import os
import random
import sys
from collections import Counter, defaultdict
from typing import Any, Dict, List, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, HERE)

SAMPLES = os.path.join(BACKEND, "exp", "samples")
UNIVERSE_MANIFEST = os.path.join(SAMPLES, "manifest_universe200.json")
ANCHOR_MANIFEST = os.path.join(SAMPLES, "manifest_anchor50.json")
HOLDOUT_MANIFEST = os.path.join(SAMPLES, "manifest_holdout60.json")

FLOOR_060 = 0.60
FLOOR_040 = 0.40


def _read(path: str) -> str:
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def _inputs(path: str) -> List[Dict[str, Any]]:
    return json.loads(_read(path))["inputs"]


def _family_maps() -> Tuple[Dict[str, str], Dict[str, str]]:
    """JD / 简历 → 岗位族 ✓✓

    ⚠️ **必须从锚定集清单取 `family` 字段**（与 `holdout_sample.py` 同款）——
    **宇宙清单里没有族字段** ⇒ 用宇宙清单反推会得到 `None` ⇒
    `None == None` 恒真 ⇒ **每一对都会被误判成「同族」** ⚠️⚠️
    （2026-12-15 实测踩过这个坑 ⇒ 族必须来自锚定集清单）✓✓
    """
    anchor = _inputs(ANCHOR_MANIFEST)
    jd_family = {it["jd"]: it.get("family") or it["jd"] for it in anchor}
    resume_family: Dict[str, str] = {}
    for it in anchor:
        if it.get("slot") == "same":
            resume_family.setdefault(it["resume"], it.get("family") or it["resume"])
    # 宇宙里出现、但锚定集没记族的新文本 ⇒ 退回「文件名」
    for it in _inputs(UNIVERSE_MANIFEST):
        jd_family.setdefault(it["jd"], it["jd"])
        resume_family.setdefault(it["resume"], it["resume"])
    return jd_family, resume_family


def pool_unseen() -> List[Dict[str, Any]]:
    """宇宙 − 锚定 − 留出 ⇒ **没用过的组合** ✓✓"""
    universe = _inputs(UNIVERSE_MANIFEST)
    used = {(it["jd"], it["resume"])
            for it in _inputs(ANCHOR_MANIFEST) + _inputs(HOLDOUT_MANIFEST)}
    return [it for it in universe if (it["jd"], it["resume"]) not in used]


def coverage_map(reqs_path: str) -> Dict[str, float]:
    """每组的覆盖度 C（**零 chat**：读已有重放产物）✓✓"""
    from scale_recal_experiment import _variant, load_group_rows, recompute
    groups = load_group_rows(reqs_path)
    spec = _variant("现制（基线）")   # 覆盖度与 γ/权重乘子无关 ⇒ 与定稿格同值 ✓✓
    cov: Dict[str, float] = {}
    for name, rows in groups.items():
        _s, c = recompute(rows, spec)
        cov[name] = c if c is not None else 0.0
    return cov


def main() -> int:
    ap = argparse.ArgumentParser(description="扩样取样：算未用池分层并按层挑组")
    ap.add_argument("--reqs", required=True, help="universe200 重放产物的 aijm_caliber_reqs.json 绝对路径")
    ap.add_argument("--out-manifest", default=os.path.join(SAMPLES, "manifest_expand.json"))
    ap.add_argument("--n-a", type=int, default=12, help="层 A 目标组数（默认 12）")
    ap.add_argument("--n-b", type=int, default=4, help="层 B 目标组数（默认 4）")
    ap.add_argument("--seed", type=int, default=20261215)
    ap.add_argument("--dry-run", action="store_true", help="只算不写 manifest")
    args = ap.parse_args()

    pool = pool_unseen()
    cov = coverage_map(args.reqs)
    jd_family, resume_family = _family_maps()

    named = [it for it in pool if it["name"] in cov]
    layerA = [it for it in named if cov[it["name"]] >= FLOOR_060]
    layerB = [it for it in named if FLOOR_040 <= cov[it["name"]] < FLOOR_060]
    layerC = [it for it in named if cov[it["name"]] < FLOOR_040]
    print(f"未用池 {len(pool)} 对（有覆盖度的 {len(named)}）")
    print(f"  层A(C≥0.60) {len(layerA)} · 层B {len(layerB)} · 层C {len(layerC)}"
          f" ⇒ **层A 占比 {len(layerA)/max(1,len(named)):.1%}**")

    rng = random.Random(args.seed)

    def _pick(items: List[Dict[str, Any]], n: int) -> List[Dict[str, Any]]:
        """按层挑，**同族优先分散**（避免整层都是同族强匹配）✓✓"""
        by_fam: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        for it in items:
            key = jd_family.get(it["jd"], it["jd"])
            by_fam[key].append(it)
        for fam in by_fam:
            rng.shuffle(by_fam[fam])
        out: List[Dict[str, Any]] = []
        fams = sorted(by_fam)
        while len(out) < n and any(by_fam[f] for f in fams):
            for f in fams:
                if by_fam[f] and len(out) < n:
                    out.append(by_fam[f].pop())
        return out

    picked = _pick(layerA, args.n_a) + _pick(layerB, args.n_b)
    print(f"  抽出 {len(picked)} 组（层A {min(args.n_a, len(layerA))} / 层B {min(args.n_b, len(layerB))}）")
    same = sum(1 for it in picked
               if jd_family.get(it["jd"]) == resume_family.get(it["resume"]))
    print(f"  其中自然同族（同 JD 族 × 同族简历）{same}/{len(picked)} 组"
          f" ⇒ 其余是跨族错配（**要的是「难配」样本，不是同族强匹配**）✓✓")

    manifest = {
        "说明": "扩样组（立项卡 J）：宇宙 − 锚定 50 − 留出 60 的未用组合，"
                "按层 A/B 分层挑出 ⇒ 供人工盲标（**并入留出集**待签字）✓✓",
        "生成时间": "2026-12-15",
        "种子": args.seed,
        "口径": {
            "覆盖度来源": "定稿格（六件 × γ=0）重放产物（**覆盖度与 γ 无关** ⇒ 现制权重同值）✓✓",
            "层A": f"C ≥ {FLOOR_060}", "层B": f"{FLOOR_040} ≤ C < {FLOOR_060}",
            "层C": f"C < {FLOOR_040}",
        },
        "inputs": [
            {"name": it["name"], "jd": it["jd"], "resume": it["resume"],
             "层": ("A:C≥0.60" if cov[it["name"]] >= FLOOR_060
                    else ("B:0.40≤C<0.60" if cov[it["name"]] >= FLOOR_040 else "C:C<0.40")),
             "覆盖度": round(cov[it["name"]], 4),
             "同族": jd_family.get(it["jd"]) == resume_family.get(it["resume"])}
            for it in picked
        ],
    }
    if not args.dry_run:
        os.makedirs(os.path.dirname(args.out_manifest), exist_ok=True)
        with open(args.out_manifest, "w", encoding="utf-8") as fh:
            json.dump(manifest, fh, ensure_ascii=False, indent=1)
        print(f"  ⇒ manifest 已写：{args.out_manifest}")
    else:
        print("  （--dry-run：未写文件）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
