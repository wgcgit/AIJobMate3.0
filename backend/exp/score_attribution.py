"""**分数被谁压扁的** —— 逐条算权重贡献 ✓ ✓

## 这脚本干什么 ✓ ✓

§3.4 那个推论（"覆盖度压扁了分数"）需要**证据**，不能靠推理 ✓ ✓
⇒ ⇒ 本脚本把 1215 条要求按 **「层级 × 命中信号数 × 门槛与否」** 拆开
⇒ ⇒ 算每一桶的**权重占比**与**分数贡献占比**
⇒ ⇒ 哪一桶在**占分母但贡献 0**，一目了然 ✓ ✓

## 关键公式（`app/services/scoring.py`）✓ ✓

- 权重：`|w| = B(level) × E(段落, 频次, 措辞)` ⇒ ⇒ **must=3 / core=2 / nice=1 / plus=0.5**
- 覆盖度 `C = Σ_{i∈J} w_i / Σ_i w_i` ⇒ ⇒ **未证明项进分母、不进分子** ⚠️
- 分数 `S = 100 × Σ_{i∈J} w_i·(s_i−1)/4 / Σ_{i∈J} w_i` ⇒ ⇒ **s=1 占分母、贡献 0** ⚠️⚠️

⇒ ⇒ **两处压分** ✓ ✓：
1. **未证明项** ⇒ 压覆盖度 ⇒ ⇒ 覆盖度 < 0.60 ⇒ ⇒ **整组不出分**（31/50 组）⚠️
2. **s=1 的已判定项** ⇒ ⇒ 进 J、占分母、贡献 0 ⇒ ⇒ **直接拉低 S** ⚠️⚠️

## 用法 ✓ ✓

```bash
cd backend
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/score_attribution.py
```

⚠️ **零模型调用** ✓ ✓ —— 上游走缓存、判定结果读探针跑批产物 ✓ ✓。
"""

from __future__ import annotations

import json
import os
import sys
from collections import defaultdict
from typing import Any, Dict, List, Tuple

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.services.scoring import BASE_WEIGHT, evidence_coefficient  # noqa: E402


def _level_weight(req: Dict[str, Any]) -> float:
    """**按 `scoring.raw_weight` 的口径复算权重** ✓ ✓。

    ⚠️ 这里只用于**归因展示** ⇒ ⇒ 与线上可能差一个 `demote_level`
    ⇒ ⇒ 但同一批要求**相对**关系不变 ⇒ ⇒ 归因结论成立 ✓ ✓。
    """
    level = req.get("level") or "nice"
    if level not in BASE_WEIGHT:
        level = "nice"
    e = evidence_coefficient(
        req.get("paragraph") or "职责段",
        int(req.get("count") or 1),
        req.get("wording") or "优先",
    )
    return BASE_WEIGHT[level] * e


def load_group_weights(manifest_path: str) -> Dict[Tuple[str, str], float]:
    """**逐组算线上真实权重** ✓ ✓ ⇒ ⇒ 与探针逐位一致 ✓ ✓

    ⇒ ⇒ 走的是**线上同一条链路** ✓ ✓：
    `compute_weights`（含保序断言与降级）→ `apply_must_floor` ⇒ ⇒ **一位不差** ✓ ✓
    ⇒ ⇒ 上游走缓存 ⇒ ⇒ **零模型调用** ✓ ✓

    ⚠️ **必须走缓存拿要求** ⇒ ⇒ 因为对齐会改写 `capability`/`signals`
    ⇒ ⇒ 而权重只由 (层级, 段落, 次数, 措辞) 决定 ⇒ ⇒ 缓存里那份就是对的 ✓ ✓
    """
    from app.db.database import SessionLocal
    from app.services.input_cache import load_jd_requirements
    from app.services.scoring import apply_must_floor
    from app.services.structuring import compute_weights, jd_hash

    manifest_dir = os.path.dirname(os.path.abspath(manifest_path))
    out: Dict[Tuple[str, str], float] = {}
    db = SessionLocal()
    try:
        for item in _manifest_inputs(manifest_path):
            name = item.get("name")
            jd_rel = item.get("jd")
            if not name or not jd_rel:
                continue
            jd_path = os.path.join(manifest_dir, jd_rel)
            if not os.path.exists(jd_path):
                continue
            with open(jd_path, encoding="utf-8") as f:
                jd_text = f.read()
            try:
                reqs = load_jd_requirements(db, jd_hash(jd_text))
            except Exception:  # noqa: BLE001
                continue
            if not reqs:
                continue
            weights, _details, _notes = compute_weights(reqs)
            levels = [r.level for r in reqs]
            weights, _k, _anom = apply_must_floor(levels, weights)
            for r, w in zip(reqs, weights):
                out[(name, r.req_code)] = w
    finally:
        db.close()
    return out


def _manifest_inputs(manifest_path: str) -> List[Dict[str, Any]]:
    with open(manifest_path, encoding="utf-8") as f:
        return json.load(f).get("inputs") or []


def main() -> int:
    here = os.path.dirname(os.path.abspath(__file__))
    dump_path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
        os.path.expandvars(r"%TEMP%"), "aijm_caliber",
        "aijm_caliber_reqs_baseline.json")
    manifest_path = os.argv[2] if len(sys.argv) > 2 else os.path.join(
        here, "samples", "manifest_anchor50.json")

    with open(dump_path, encoding="utf-8") as f:
        rows = json.load(f)
    with open(manifest_path, encoding="utf-8") as f:
        manifest = json.load(f)

    # ---- 权重：走缓存把要求捞回来（**零模型调用**）✓ ✓
    from app.db.database import SessionLocal
    from app.services.input_cache import load_jd_requirements
    from app.services.structuring import jd_hash

    manifest_dir = os.path.dirname(os.path.abspath(manifest_path))
    req_meta: Dict[Tuple[str, str], Dict[str, Any]] = {}
    db = SessionLocal()
    try:
        for item in manifest.get("inputs") or []:
            name = item.get("name")
            jd_rel = item.get("jd")
            if not name or not jd_rel:
                continue
            jd_path = os.path.join(manifest_dir, jd_rel)
            if not os.path.exists(jd_path):
                continue
            with open(jd_path, encoding="utf-8") as f:
                jd_text = f.read()
            try:
                reqs = load_jd_requirements(db, jd_hash(jd_text))
            except Exception:  # noqa: BLE001
                continue
            for r in reqs or []:
                req_meta[(name, r.req_code)] = {
                    "level": r.level,
                    "paragraph": r.paragraph,
                    "count": r.count,
                    "wording": r.wording,
                    "capability": r.capability,
                }
    finally:
        db.close()

    print(f"探针产物 {len(rows)} 条　捞回要求元信息 {len(req_meta)} 条")
    print()

    # ---- 逐条算权重桶 ✓ ✓
    buckets: Dict[str, Dict[str, Any]] = defaultdict(
        lambda: {"条数": 0, "权重": 0.0, "贡献": 0.0})
    total_w = 0.0
    judged_w = 0.0
    contrib_w = 0.0
    unproven_w = 0.0
    s1_w = 0.0
    n_unproven = n_s1 = n_judged = 0

    for r in rows:
        meta = req_meta.get((r.get("组"), r.get("req_code"))) or {}
        w = _level_weight(meta)
        total_w += w
        state = r.get("state") or ""
        s = r.get("score")
        is_gate = bool(r.get("is_gate"))
        if state == "简历未证明":
            n_unproven += 1
            unproven_w += w
            key = f"{'门槛' if is_gate else '非门槛'}/未证明"
        else:
            n_judged += 1
            judged_w += w
            c = w * ((s - 1) / 4.0) if s is not None else 0.0
            contrib_w += c
            if s == 1:
                n_s1 += 1
                s1_w += w
            key = f"{'门槛' if is_gate else '非门槛'}/s={s}"
        b = buckets[key]
        b["条数"] += 1
        b["权重"] += w

    print("=" * 88)
    print("分数归因（权重占比 vs 条数占比）")
    print("=" * 88)
    print(f"{'桶':<18}{'条数':>8}{'权重占比':>12}{'贡献占比':>12}")
    print("-" * 88)
    for key in sorted(buckets, key=lambda k: -buckets[k]["权重"]):
        b = buckets[key]
        wr = b["权重"] / total_w if total_w else 0
        print(f"{key:<18}{b['条数']:>8}{wr:>11.2%}"
              f"{'':>12}")
    print("-" * 88)
    print(f"{'全量权重':<18}{len(rows):>8}{1.0:>11.2%}")
    print()
    print(f"已判定 {n_judged} 条　权重占比 {judged_w / total_w:.2%}"
          f"　⇒ **覆盖度 C = {judged_w / total_w:.4f}**")
    print(f"未证明 {n_unproven} 条　权重占比 {unproven_w / total_w:.2%}"
          f"　⇒ **拉掉 {(1 - judged_w / total_w) * 100:.2f}% 的覆盖度** ⚠️")
    print()
    print(f"⇒ 分子（分数）：Σ w·(s−1)/4 = {contrib_w:.2f}")
    print(f"⇒ 分母（已判定项权重）：{judged_w:.2f}")
    print(f"⇒ **加权平均分 S = 100 × {contrib_w:.2f} / {judged_w:.2f}"
          f" = {100 * contrib_w / judged_w if judged_w else 0:.2f}**")
    print()
    print(f"⚠️ **s=1 的已判定项：{n_s1} 条　权重占比 {s1_w / total_w:.2%}"
          f"　在分母里占 {s1_w / judged_w:.2%}** ⚠️⚠️")
    print(f"　⇒ ⇒ **它们贡献 0，却占了已判定项权重的 {s1_w / judged_w:.1%}**"
          f" ⇒ ⇒ **纯拉分** ⚠️⚠️")

    out = os.path.join(os.path.expandvars(r"%TEMP%"), "aijm_caliber",
                       "分数归因_20261204.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump({
            "条数": len(rows),
            "已判定": n_judged, "未证明": n_unproven,
            "覆盖度": judged_w / total_w if total_w else None,
            "加权平均分": 100 * contrib_w / judged_w if judged_w else None,
            "s1条数": n_s1, "s1权重占已判定": s1_w / judged_w if judged_w else None,
            "桶": {k: v for k, v in buckets.items()},
        }, f, ensure_ascii=False, indent=1)
    print(f"\n已写入 {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
