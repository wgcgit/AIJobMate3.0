"""计数口径探针 —— **不调模型**，把三种命中口径放在同一份要求集上比

## 为什么要有这个 ✓ ✓

模型路径的命中数吃的是「**模型报上来且校验通过的**信号」，
纯计算路径吃的是「**匹配器在证据里算出来的**信号」——
**两边的命中集合来源不同** ⇒ 同一条要求差一档 ⇒ 分数差一大截（实测 −28.41）。

`docs/V3.1-稳定性实测报告.md` §3.2 提的修法 ① 是
「**边界项不看模型**：模型只判『证据算不算数』，档位按锚定表直接落」。

⚠️ **这条修法会动分数基线** ✓ ✓ ⇒ 动手前必须先量清楚它动多少 ✓ ✓。
本脚本就是量这个的 —— **零模型调用** ✓ ✓（对齐是纯检索 ✓ ✓）。

## 三种口径 ✓ ✓

| 口径 | 命中数来自 | 证据集 |
|---|---|---|
| `pure` | 匹配器 | **全部**证据（纯计算路径） |
| `model_now` | 模型报上来且校验通过的信号 | **模型采纳**的证据 |
| `model_new` | **匹配器** | **模型采纳**的证据（修法 ①） |

`model_new` = 模型只判归属（采纳哪几条证据），命中数与档位由规则算。

## 用法 ✓ ✓

```bash
cd backend
PYTHONIOENCODING=utf-8 PYTHONPATH=. .venv/Scripts/python.exe exp/counting_basis_probe.py \\
  --snapshot <快照目录>/fixed.json --trace <快照目录>/trace_model.json
```

⚠️ **快照存的是「对齐前」的要求集** ✓ ✓ —— 命中信号依赖对齐回填的 `signals`，
所以本脚本**必须先跑一遍 `align_requirements`**（纯检索，零模型调用）✓ ✓。
（不跑对齐就重算 = 用错了信号全集 ⇒ 数出来的命中数是假的 ✓ ✗）
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.db.database import SessionLocal  # noqa: E402
from app.services.alignment import align_requirements  # noqa: E402
from app.services.anchors import (  # noqa: E402
    AcceptedEvidence,
    apply_anchor_table,
    compute_anchors,
    count_hit_signals,
    extract_counting_groups,
    select_best,
)
from app.services.judging import (  # noqa: E402
    effective_signals,
    evidence_haystack,
    hit_signals,
    judge_requirement,
)
from app.services.structuring import StructuredRequirement  # noqa: E402
from app.services.vocabulary_loader import load_index  # noqa: E402


def _requirements_from_snapshot(rows: List[Dict[str, Any]]) -> List[StructuredRequirement]:
    """快照里的要求集 → 要求对象（**对齐前**）"""
    return [StructuredRequirement(**row) for row in rows]


def _evidences_from_snapshot(rows: List[Dict[str, Any]]):
    from app.services.evidence import EvidenceBlock

    return [EvidenceBlock(**row) for row in rows]


def _matcher_hits(requirement: StructuredRequirement, evidence) -> List[str]:
    """这条证据命中的规范信号 —— **用匹配器算，不用模型报的**"""
    signals = effective_signals(requirement)
    if not signals:
        return []
    return hit_signals(evidence_haystack(evidence), signals)


def _tier_from_accepted(
    requirement: StructuredRequirement,
    accepted_evidences: List[Any],
    required_signals_hit: int = 2,
):
    """按「模型采纳的证据 + 匹配器算出的命中数」落档

    与模型路径的差别**只有一处**：命中信号从「模型报上来的」换成「匹配器算的」。
    角色、时效、量化、规模全部照旧取自模型采纳的证据 ✓ ✓。
    """
    counting = [
        AcceptedEvidence(evidence=ev, hit_signals=_matcher_hits(requirement, ev))
        for ev in accepted_evidences
    ]
    best = select_best(counting)
    role = (best.evidence.role or "参与") if best else "参与"
    facts = compute_anchors(requirement, counting, role)
    state, score = apply_anchor_table(facts, required_signals_hit)
    return state, score, facts.hit_signal_count


def _aggregate(weights: List[float], judgements: List[Dict[str, Any]]) -> float:
    """复算内部加权分 —— **与 `live_run.raw_score` 同一公式** ✓ ✓"""
    judged = [
        (w, j.get("score"))
        for w, j in zip(weights, judgements)
        if j.get("state") != "简历未证明"
    ]
    denom = sum(w for w, _ in judged)
    if denom <= 0:
        return 0.0
    acc = sum(w * ((s - 1) / 4.0) for w, s in judged if s is not None)
    return 100.0 * acc / denom


def main() -> int:
    parser = argparse.ArgumentParser(description="计数口径探针")
    parser.add_argument("--snapshot", required=True, help="fixed.json（要求集+证据集）")
    parser.add_argument("--trace", required=True, help="trace_model.json（模型路径轨迹）")
    parser.add_argument("--required-signals-hit", type=int, default=2)
    parser.add_argument("--verbose", action="store_true", help="打印改动条目的命中信号")
    args = parser.parse_args()

    snap = json.loads(Path(args.snapshot).read_text(encoding="utf-8"))
    trace = json.loads(Path(args.trace).read_text(encoding="utf-8"))

    requirements = _requirements_from_snapshot(snap["requirements"])
    evidences = _evidences_from_snapshot(snap["evidences"])
    by_code = {ev.ev_code: ev for ev in evidences}

    # ⚠️ **对齐必须先跑** ✓ ✓ —— 命中信号依赖对齐回填的 `signals`，
    # 快照存的是对齐前的要求集 ⇒ 不对齐就是用错信号全集 ✓ ✓。
    db = SessionLocal()
    try:
        index = load_index(db, with_vectors=False)
        alignment = align_requirements(requirements, index)
    finally:
        db.close()

    trace_j = {j["req_code"]: j for j in trace.get("judgements", [])}
    weights = list(trace.get("weights", []))

    rows: List[Dict[str, Any]] = []
    for idx, req in enumerate(requirements):
        tj = trace_j.get(req.req_code, {})
        accepted_codes = list(tj.get("accepted") or [])
        accepted_evs = [by_code[c] for c in accepted_codes if c in by_code]

        pure = judge_requirement(
            req, evidences, required_signals_hit=args.required_signals_hit)

        # ⚠️ **候选集为空 ⇒ 简历未证明** ✓ ✓ —— 这是「检索为空」，
        # 不是「命中 0 项」✓ ✗（两者在锚定表里落不同的档 ✓ ✓）。
        # 轨迹里模型路径判「简历未证明」**只可能**是候选集为空 ✓ ✓
        # （候选集非空时永远落档，不会写未证明 ✓ ✓）。
        if tj.get("state") == "简历未证明":
            new_state, new_score, new_count = "简历未证明", None, 0
        else:
            new_state, new_score, new_count = _tier_from_accepted(
                req, accepted_evs, args.required_signals_hit)

        groups = extract_counting_groups(req)
        model_hits = sorted({
            s for s in (tj.get("accepted_detail") or [])
            for s in (s.get("hit_signals") or [])
        }) if tj.get("accepted_detail") else []

        counted_signals: List[str] = []
        for ev in accepted_evs:
            for s in _matcher_hits(req, ev):
                if s not in counted_signals:
                    counted_signals.append(s)

        rows.append({
            "req_code": req.req_code,
            "text": req.text,
            "level": req.level,
            "counting_basis": (req.search_trace or {}).get("counting_basis"),
            "accepted": accepted_codes,
            "model_now": {
                "state": tj.get("state"),
                "score": tj.get("score"),
                "count": tj.get("hit_signal_count"),
            },
            "model_new": {
                "state": new_state,
                "score": new_score,
                "count": new_count,
            },
            "pure": {
                "state": pure.state,
                "score": pure.score,
                "count": pure.hit_signal_count,
            },
            "pure_count_trace": tj.get("pure_hit_count"),
            "model_reported_hits": model_hits,
            "counted_signals": counted_signals,
            "counting_groups": groups,
        })

    # ---- 三种口径的总分 ----
    weights = weights or [1.0] * len(rows)
    def _scores(key: str) -> List[Dict[str, Any]]:
        return [{"state": r[key]["state"], "score": r[key]["score"]} for r in rows]

    print(f"对齐：{alignment.aligned} / {len(requirements)} 条挂靠到标准标签")
    if alignment.unaligned:
        print(f"未挂靠：{len(alignment.unaligned)} 条 → {alignment.unaligned[:5]}")

    print("\n=== 逐条 ===")
    print(f"{'要求':<4} {'层级':<5} {'模型(现在)':<12} {'模型(修法①)':<12} "
          f"{'纯计算':<12} {'命中数 现在→新→纯':<18}")
    changed = 0
    for r in rows:
        mn, mx, pu = r["model_now"], r["model_new"], r["pure"]
        now = f"{mn['state']}/{mn['score']}"
        new = f"{mx['state']}/{mx['score']}"
        pure = f"{pu['state']}/{pu['score']}"
        counts = f"{mn['count']}→{mx['count']}→{pu['count']}"
        if now != new:
            changed += 1
        print(f"{r['req_code']:<4} {r['level']:<5} {now:<12} {new:<12} "
              f"{pure:<12} {counts:<18}")
        if changed and args.verbose:
            print(f"      命中信号（匹配器）：{'、'.join(r['counted_signals']) or '（无）'}")
            grp = r["counting_groups"] or {}
            print(f"      细项组：{'、'.join(grp.get('aspects') or []) or '（无）'}")
            print(f"      身份组：{'、'.join(grp.get('identity') or []) or '（无）'}")

    agg_now = _aggregate(weights, _scores("model_now"))
    agg_new = _aggregate(weights, _scores("model_new"))
    agg_pure = _aggregate(weights, _scores("pure"))
    print("\n=== 总分 ===")
    print(f"  模型路径（现在）    = {agg_now:.4f}")
    print(f"  模型路径（修法①）  = {agg_new:.4f}   （Δ = {agg_new - agg_now:+.4f}）")
    print(f"  纯计算路径         = {agg_pure:.4f}   （Δ = {agg_pure - agg_new:+.4f}）")
    print(f"  修法①改变的条数     = {changed} / {len(rows)}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
