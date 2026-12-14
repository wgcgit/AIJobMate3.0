# -*- coding: utf-8 -*-
"""留出集抽样 —— 从「生产同款可重放样本宇宙」里随机抽 60 组（盲标留出集）。

口径说明（**不重写既有口径**，只复用既有工具）：

* 样本宇宙 = ``exp/samples/`` 里的 JD × 简历，**且两者都在 ``model_input_cache`` 命中**
  ⇒ 该对可以**零 chat 模型调用**离线重放（``exp/caliber_probe.py`` 走缓存）。
* 既有 50 组（``manifest_anchor50.json``）**全部排除** ⇒ 余下候选对就是「未见过的对」。
* 抽样**不按 same/cross 设计标签挑**，而是**在候选对上均匀随机**（固定种子），
  ⇒ 得到的是自然分布；设计标签只在**控制器侧**记录，用于事后描述分布。

⚠️ 本脚本**只读**数据库，**不写**任何业务表；产物只落 ``exp/samples/`` 与 ``exp/holdout/``。
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

SAMPLES = BACKEND / "exp" / "samples"
ANCHOR_MANIFEST = SAMPLES / "manifest_anchor50.json"
DEFAULT_OUT = SAMPLES / "manifest_holdout60.json"
DEFAULT_STATS = BACKEND / "exp" / "holdout" / "holdout60_sampling_stats.json"

SEED = 20261214
N_SAMPLE = 60


def _read(path: Path) -> str:
    text = path.read_text(encoding="utf-8")
    return text.replace("\r\n", "\n")


def _cache_hits() -> tuple[list[str], list[str]]:
    """返回 (JD 文件名列表, 简历文件名列表)，只保留**缓存命中**的那些。"""
    from app.db.database import SessionLocal
    from app.services.analysis import resume_hash
    from app.services.input_cache import (
        load_jd_requirements,
        load_resume_evidences,
    )
    from app.services.structuring import jd_hash

    jd_files = sorted(p.name for p in SAMPLES.glob("jd_*.txt"))
    resume_files = sorted(p.name for p in SAMPLES.glob("resume_*.txt"))

    db = SessionLocal()
    try:
        jd_ok, resume_ok = [], []
        for name in jd_files:
            text = _read(SAMPLES / name)
            if load_jd_requirements(db, jd_hash(text)) is not None:
                jd_ok.append(name)
        for name in resume_files:
            text = _read(SAMPLES / name)
            if load_resume_evidences(db, resume_hash(text)) is not None:
                resume_ok.append(name)
    finally:
        db.close()
    return jd_ok, resume_ok


def main() -> int:
    ap = argparse.ArgumentParser(description="留出集抽样（60 组，随机种子固定）")
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    ap.add_argument("--stats", default=str(DEFAULT_STATS))
    ap.add_argument("--n", type=int, default=N_SAMPLE)
    ap.add_argument("--seed", type=int, default=SEED)
    args = ap.parse_args()

    anchor = json.loads(_read(ANCHOR_MANIFEST))
    anchor_inputs = anchor["inputs"]
    anchor_pairs = {(it["jd"], it["resume"]) for it in anchor_inputs}

    # 设计标签（控制器侧信息）：每个 JD 的「同族简历」集合
    same_by_jd: dict[str, set[str]] = {}
    for it in anchor_inputs:
        same_by_jd.setdefault(it["jd"], set())
        if it.get("slot") == "same":
            same_by_jd[it["jd"]].add(it["resume"])

    jd_ok, resume_ok = _cache_hits()
    universe = [(jd, rs) for jd in jd_ok for rs in resume_ok]
    candidates = [p for p in universe if p not in anchor_pairs]

    rng = random.Random(args.seed)
    picked = rng.sample(sorted(candidates), args.n)
    picked.sort()

    inputs = []
    for idx, (jd, rs) in enumerate(picked, start=1):
        inputs.append({"name": f"留出_{idx:02d}", "jd": jd, "resume": rs})

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(
            {
                "说明": (
                    "**留出集盲标包（60 组）** —— 从生产同款可重放样本宇宙里"
                    f"**固定种子随机抽**（seed={args.seed}）得到，**已排除既有 50 组**，"
                    "**未按 same/cross 设计标签挑选** ⇒ 自然分布。"
                    "⚠️ **本清单不带答案、不带设计标签** ✓ ✓。路径相对本文件所在目录 ✓ ✓。"
                ),
                "seed": args.seed,
                "inputs": inputs,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    # 对照用合并清单：既有 50 组 + 新抽 60 组 ⇒ 同一次重放里跑完，
    # 好让「50 组是否仍复现 post3 基线」与「60 组」在同一代码版本下比。
    combo_path = out_path.with_name("manifest_anchor50_plus_holdout60.json")
    combo_inputs = [
        {"name": it["name"], "jd": it["jd"], "resume": it["resume"]}
        for it in anchor_inputs
    ] + inputs
    combo_path.write_text(
        json.dumps(
            {
                "说明": (
                    "**对照合并清单** = 既有 50 组 + 留出集 60 组 = 110 组。"
                    "用途：同一次零模型重放里跑完 ⇒ 既能取留出集产物，"
                    "又能验证「50 组是否仍复现 post3 基线（同一代码版本）」。"
                    "⚠️ **本清单不带答案、不带设计标签** ✓ ✓。"
                ),
                "seed": args.seed,
                "inputs": combo_inputs,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    # ---- 控制器侧分布统计 ----
    # **自然族**（resume 自己所属的岗位族，由它在 50 组里当「同族」时反推）
    jd_family = {it["jd"]: it["family"] for it in anchor_inputs}
    resume_family: dict[str, str] = {}
    for it in anchor_inputs:
        if it.get("slot") == "same":
            resume_family.setdefault(it["resume"], it["family"])

    def _natural_same(jd: str, rs: str) -> bool:
        return jd_family.get(jd) == resume_family.get(rs)

    def _tag(jd: str, rs: str) -> str:
        if _natural_same(jd, rs):
            return "自然同族"
        if rs in resume_family:
            return "异族（同族简历但本族未用过）"
        return "异族（纯跨族填充简历）"

    anchor_tags: dict[str, int] = {}
    for it in anchor_inputs:
        t = "自然同族" if _natural_same(it["jd"], it["resume"]) else "异族"
        anchor_tags[t] = anchor_tags.get(t, 0) + 1
    picked_tags: dict[str, int] = {}
    for jd, rs in picked:
        t = _tag(jd, rs)
        picked_tags[t] = picked_tags.get(t, 0) + 1

    stats = {
        "种子": args.seed,
        "抽样数": len(picked),
        "宇宙": {
            "缓存命中的 JD": len(jd_ok),
            "缓存命中的简历": len(resume_ok),
            "可重放对": len(universe),
            "排除既有 50 组后候选对": len(candidates),
            "宇宙里「自然同族」对总数": sum(
                1 for jd, rs in universe if _natural_same(jd, rs)
            ),
            "自然同族对里已被 50 组用掉": sum(
                1 for jd, rs in universe if _natural_same(jd, rs)
                and (jd, rs) in anchor_pairs
            ),
        },
        "既有 50 组的设计标签分布": anchor_tags,
        "抽中 60 组的设计标签分布": picked_tags,
        "抽中明细（控制器侧）": [
            {"name": f"留出_{i:02d}", "jd": jd, "resume": rs, "设计标签": _tag(jd, rs)}
            for i, (jd, rs) in enumerate(picked, start=1)
        ],
    }
    stats_path = Path(args.stats)
    stats_path.parent.mkdir(parents=True, exist_ok=True)
    stats_path.write_text(
        json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    print(f"JD 命中 {len(jd_ok)} / 简历命中 {len(resume_ok)} ⇒ 可重放对 {len(universe)}")
    print(f"排除既有 50 组后候选 {len(candidates)} ⇒ 抽出 {len(picked)} 组（seed={args.seed}）")
    print(f"清单已写入 {out_path}")
    print(f"对照合并清单（110 组）已写入 {combo_path}")
    print(f"分布统计已写入 {stats_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
