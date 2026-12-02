"""稳定性实验台 —— 同一输入连跑 N 次，量**真值极差**并拆方差来源

## 为什么要有这个 ✓ ✓

PRD §上线门槛第 2 条：「**同一输入连跑三次**，极差不大于 8 的比例不低于 90%」。

⚠️ **这条从来没有被正确测过** ✓ ✗：
- 文档里的 33.87 / 25.96 / 31.62 来自**三个不同的代码版本** ✓ ✗ —— 比的是版本差异 ✓ ✗；
- 文档里的 35.4 / 17.0 是**串行实现 vs 并行实现**两个不同实现的差 ✓ ✗
  —— 那是**实现差异**，不是**随机波动** ✓ ✗。

⇒ **同代码的三连跑基线根本不存在** ✓ ✗。

## 这个台子量什么 ✓ ✓

| 量 | 是什么 | 为什么 |
|---|---|---|
| **真值极差** | N 次**独立全流程**跑出来的总分极差 | 门槛 2 要的就是这个数 ✓ ✓ |
| **产品自估** | 每次跑**内部**稳定性报告给出的 `range` | 产品现在就是拿它判「低稳定」的 ✓ ✓ |
| **差距** | 自估 vs 真值 | ⚠️ **自估只重采样 must 项与权重前三项** ✓ ✗ ⇒ 其余项的波动**它看不见** ✓ ✗ ⇒ **自估必然低估真值** ✓ ✗ —— 这个差距有多大，要量出来才知道 ✓ ✓ |
| **方差归因** | 结构化 / 证据 / 判定 / 聚合放大 | 极差大**不等于**判定不稳 ✓ ✗ —— 换个地方修就白修 ✓ ✗ |

## 用法 ✓ ✓

```bash
cd backend
PYTHONIOENCODING=utf-8 PYTHONPATH=. .venv/Scripts/python.exe exp/stability_rig.py \\
  --runs 3 --out <输出目录>/run1.json
```

⚠️ **每次跑都是全流程真模型** ✓ ✓ —— 一次约 43 次调用 ✓ ✓。
⚠️ **调用量 = runs × 每次的调用数** ✓ ✓ —— 配额是**与 zhouyi_seg1_v2 共用的** ✓ ⚠️
→ **先想清楚要几轮再跑** ✓ ✓。

## 三种跑法分别回答什么问题 ✓ ✓

| 跑法 | 命令 | 回答 |
|---|---|---|
| **完全独立**（默认） | 不带 `--snapshot` | 门槛 2 的真答案：用户把同一份 JD 简历**提交三次**会看到什么 ✓ ✓ |
| **固定要求集** | `--snapshot PATH`（已存在） | **只**量判定波动 ✓ ✓ —— 要求集与证据被钉死 ⇒ 分数差只可能来自判定 ✓ ✓ |
| **生产口径**（默认）✓ ✓ | 不带 `--with-stability` | 与生产一致的稳定性 ✓ ✓（2026-12-02 起生产不采样 ✓ ✓）⇒ 22 次调用/次 ✓ ✓ |
| **回归哨兵** | `--with-stability` | 判定层是否还确定 ✓ ✓（开着采样 ⇒ 极差一旦变大就是回归了 ✓ ✓）⇒ 40—58 次调用/次 ⚠️ |
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.db.database import SessionLocal  # noqa: E402
from app.models.user import User  # noqa: E402
from app.services.llm import LLMClient  # noqa: E402
from app.services.vocabulary_loader import load_index  # noqa: E402

# ⚠️ **复用 live_run 的那一份** ✓ ✓ —— 「同一件事只许一份实现」✓ ✓
# → 快照机制、JD/简历样本、分数复算公式都**不许各写一份** ✓ ✗（会漂 ✓ ✗）
from live_run import JD, RESUME, InputSnapshot, raw_score  # noqa: E402


# ---------------------------------------------------------------- 采集


def _one_run(
    jd_text: str,
    resume_text: str,
    index,
    snapshot_path: str,
    snapshot_write: bool,
    stability_enabled: bool,
    write_cache: bool = False,
) -> Dict[str, Any]:
    """跑一次，采一份数据 ✓ ✓ —— **每次都是全新的 client** ✓ ✓
    ⇒ 不共享调用缓存 ⇒ 真的是「重新跑一遍」✓ ✓。

    ⚠️ **`write_cache` 是「生产口径」的开关** ✓ ✓ ——
    生产里用户把同一份 JD 简历**提交三次** ⇒
    第 2、3 次走**上游缓存**（要求集 / 证据集按内容哈希复用）✓ ✓
    ⇒ 上游方差为 0 ✓ ✓。
    ⇒ 台子默认**不写缓存** ✓ —— 不写才是「每次都是全新的上游」那个对照组 ✓ ✓。

    ⚠️ **缓存的读写都在 API 层** ✓ ✓（`app/api/v1/analysis.py` 的
    `_load_cached_inputs` / `persist_analysis`）⇒
    台子不走那条路 ⇒ **必须自己做同一件事**，否则量到的不是生产口径 ✓ ✗。
    ⇒ 调的是**同一份实现** ✓ ✓（`app/services/input_cache.py` ✓ ✓）。
    """
    from app.services.analysis import run_analysis

    llm = LLMClient()
    snapshot = None
    stored_requirements = None
    stored_evidences = None
    if write_cache:
        # ⚠️ **先读缓存** ✓ ✓ —— 生产里第 2、3 次提交命中缓存 ⇒
        # 上游（结构化 + 抽证）**不重跑** ⇒ 上游方差为 0 ✓ ✓。
        # 调的是 API 层用的**同一份实现** ✓ ✓。
        from app.services.analysis import resume_hash
        from app.services.input_cache import (
            load_jd_requirements,
            load_resume_evidences,
        )
        from app.services.structuring import jd_hash

        s = SessionLocal()
        try:
            stored_requirements = load_jd_requirements(s, jd_hash(jd_text))
            stored_evidences = load_resume_evidences(
                s, resume_hash(resume_text))
        finally:
            s.close()
    try:
        if snapshot_path:
            snapshot = InputSnapshot(snapshot_path, write=snapshot_write)
            snapshot.install()
        started = time.monotonic()
        result = run_analysis(
            jd_text=jd_text,
            resume_text=resume_text,
            llm=llm,
            index=index,
            alpha=0.0,
            band_thresholds={"优秀": 80, "良好": 60, "一般": 40},
            band_enabled=True,
            stability_enabled=stability_enabled,
            stored_requirements=stored_requirements,
            stored_evidences=stored_evidences,
        )
        elapsed = time.monotonic() - started
    finally:
        if snapshot is not None:
            snapshot.save()
            snapshot.restore()

    # ⚠️ **上游缓存也要写** ✓ ✓ ——
    # 生产路径（`persist_analysis` 的「1.5」段）写它 ⇒
    # 用户第二次提交同一份 JD 简历时**命中缓存** ⇒ 上游方差为 0 ✓ ✓。
    # 台子不走落库路径 ⇒ 不写就量不到生产口径 ✓ ✗。
    # ⇒ **调的是同一份实现** ✓ ✓（`app/services/input_cache.py` ✓ ✓）。
    if write_cache:
        from app.services.input_cache import (
            store_jd_requirements,
            store_resume_evidences,
        )
        from app.services.structuring import StructuredRequirement

        db = SessionLocal()
        try:
            if result.structure_cacheable and result.structured_requirements:
                store_jd_requirements(
                    db,
                    result.jd_hash,
                    [StructuredRequirement(**row)
                     for row in result.structured_requirements],
                )
            if result.evidence_cacheable and result.evidences:
                store_resume_evidences(db, result.resume_hash, result.evidences)
            db.commit()
        finally:
            db.close()

    meter = getattr(llm, "meter", None)
    judgements = {
        j.req_code: {"state": j.state, "score": j.score}
        for j in result.judgements
    }
    # ⚠️ **逐条轨迹也要记** ✓ ✓ ——
    # 判定在跳时，「跳的是哪一条、为什么跳」只有轨迹里查得到 ✓ ✗
    # （分数只看得出结果，看不出是哪条、也不知道是**模型少报**还是
    # **模型这次没采纳那条证据** ✓ ✗）。
    traces = {}
    for j in result.judgements:
        tr = j.search_trace if isinstance(j.search_trace, dict) else {}
        traces[j.req_code] = {
            "accepted": list(tr.get("accepted") or []),
            "rejected_codes": [
                r.get("ev_code") for r in (tr.get("rejected") or [])
                if isinstance(r, dict)
            ],
            "hit_signal_count": tr.get("hit_signal_count"),
            "model_hit_signal_count": tr.get("model_hit_signal_count"),
            "counted_hit_signals": list(tr.get("counted_hit_signals") or []),
            "pure_hit_count": tr.get("pure_hit_count"),
            "hits_basis": tr.get("hits_basis"),
            "judge_path": tr.get("judge_path"),
        }
    texts = {r.req_code: r.text for r in result.requirements}
    stab = result.stability.to_dict() if result.stability else None

    # ⚠️ **采样没跑 ⇒ 没有自估** ✓ ✓ —— 不许拿 0.0 冒充「完美稳定」✓ ✗
    # → `StabilityReport` 关掉时是 `samples=0, range=0.0` ✓ ✗
    #   0.0 会被读成「极差 0」✓ ✗ —— 那是**没测** ✓ ✗，不是**很稳** ✓ ✗。
    self_estimate = None
    if stab and (stab.get("samples") or 0) > 0:
        self_estimate = stab.get("range")

    return {
        "score": result.aggregate.score if result.aggregate else None,
        "raw_score": raw_score(result),
        "coverage": result.aggregate.coverage if result.aggregate else None,
        "requirement_set_hash": result.requirement_set_hash,
        "requirement_count": len(result.requirements),
        "evidence_count": len(result.evidences),
        "requirement_texts": texts,
        "judgements": judgements,
        "traces": traces,
        "stability": stab,
        "in_run_range": self_estimate,
        "in_run_low": (stab or {}).get("low"),
        "elapsed_seconds": round(elapsed, 2),
        "llm_calls": result.llm_calls,
        "meter": meter.to_dict() if meter else None,
        "stage_timings": dict(result.stage_timings or {}),
        "degraded": result.degraded,
        "notes": list(result.notes or [])[:20],
    }


# ---------------------------------------------------------------- 分析


def analyse(runs: List[Dict[str, Any]]) -> Dict[str, Any]:
    """把 N 次跑的结果**拆开看** ✓ ✓ —— 极差只是结论，方差来源才是行动项 ✓ ✓"""
    scores = [r["score"] for r in runs if r["score"] is not None]
    raw_scores = [r["raw_score"] for r in runs]
    true_range = (max(scores) - min(scores)) if len(scores) >= 2 else None
    raw_range = (max(raw_scores) - min(raw_scores)) if len(raw_scores) >= 2 else None

    # ---- 要求集是否一致（不一致 ⇒ 结构化本身就在波动）✓ ✓
    hashes = {r["requirement_set_hash"] for r in runs}
    common_codes = set.intersection(
        *[set(r["requirement_texts"]) for r in runs]
    ) if runs else set()

    # ---- 逐条：状态/分数在几轮之间跳了 ✓ ✓
    flips: List[Dict[str, Any]] = []
    for code in sorted(common_codes):
        seen = {}
        for idx, r in enumerate(runs):
            j = r["judgements"].get(code)
            if j is None:
                continue
            seen.setdefault((j["state"], j["score"]), []).append(idx + 1)
        if len(seen) > 1:
            flips.append({
                "req_code": code,
                "text": runs[0]["requirement_texts"].get(code, ""),
                "variants": [
                    {"state": k[0], "score": k[1], "runs": v}
                    for k, v in seen.items()
                ],
            })

    # ---- 内建自估 vs 真值 ✓ ✓
    self_estimates = [r["in_run_range"] for r in runs
                      if r["in_run_range"] is not None]
    self_mean = statistics.mean(self_estimates) if self_estimates else None

    # ---- 归因 ✓ ✓
    attribution = {
        "要求集是否一致": len(hashes) <= 1,
        "要求集哈希": sorted(hashes),
        "证据条数": [r["evidence_count"] for r in runs],
        "判定翻转条数": len(flips),
        "共同要求条数": len(common_codes),
        "翻转率": (
            round(len(flips) / len(common_codes), 4) if common_codes else None
        ),
    }

    return {
        "runs": len(runs),
        "scores": scores,
        "raw_scores": raw_scores,
        "真值极差": true_range,
        "复算分极差": raw_range,
        "内建自估极差": [r["in_run_range"] for r in runs],
        "内建自估均值": self_mean,
        "自估与真值的比": (
            round(self_mean / true_range, 3)
            if (self_mean is not None and true_range) else None
        ),
        "翻转明细": flips,
        "归因": attribution,
        "门槛达标": (
            # ⚠️ **按 PRD 的口径** ✓ ✓ —— 极差 ≤8 ✓ ✓
            # 比例统计要在**多个输入**上做 ✓ ✓ —— 这里是**单个输入** ✓ ✓
            # ⇒ 这个布尔只说明「这一个输入达不达标」✓ ✓，不是总体比例 ✓ ✗
            true_range is not None and true_range <= 8
        ),
    }


# ---------------------------------------------------------------- 主流程


def main() -> int:
    parser = argparse.ArgumentParser(description="稳定性实验台")
    parser.add_argument("--runs", type=int, default=3, help="连跑几次（≥3 才有极差）")
    parser.add_argument("--jd-file", default="", help="JD 文本文件（默认用内置样本）")
    parser.add_argument("--resume-file", default="", help="简历文本文件（默认用内置样本）")
    parser.add_argument("--snapshot", default="", help="结构化与证据的快照（给了就固定要求集）")
    parser.add_argument("--no-snapshot-write", action="store_true", help="只读快照，不回写")
    parser.add_argument(
        "--with-stability", action="store_true",
        help="**开着内建采样**（回归哨兵模式）✓ ✓ —— "
             "⚠️ **默认是关掉的** ✓ ✓：生产路径 2026-12-02 起不采样 ✓ ✓ ⇒ "
             "**默认这一档才是生产口径** ✓ ✓；"
             "开着采样是**哨兵**（判定层一旦被改回吃模型，极差会立刻变大）✓ ✓",
    )
    parser.add_argument("--no-stability", action="store_true",
                        help="= 默认（显式写出来用）✓ ✓")
    parser.add_argument("--out", default="", help="把报告写成 JSON")
    parser.add_argument(
        "--pure", action="store_true",
        help="走**纯计算**路径（不调模型）—— **对照组** ✓ ✓："
             "纯计算是确定性的 ⇒ 极差应当**恒为 0** ✓ ✓；"
             "若不为 0 ⇒ **台子本身有问题** ✓ ✓（不是模型不稳 ✓ ✗）",
    )
    parser.add_argument(
        "--cache", action="store_true",
        help="⚠️ **写上游缓存**（要求集 / 证据集按内容哈希复用）✓ ✓ —— "
             "**这才是生产口径** ✓ ✓：生产里用户把同一份 JD 简历提交三次 ⇒ "
             "第 2、3 次命中缓存 ⇒ 上游方差为 0 ✓ ✓。"
             "默认**不写** ⇒ 每次都是全新的上游（对照组）✓ ✓。",
    )
    args = parser.parse_args()

    if args.pure:
        # 与 `live_run.py` 同一套做法 ✓ ✓ —— 改的是 settings 对象，
        # 它在 `run_analysis` 里是**调用时**读的 ✓ ✓
        from app.services import analysis as analysis_mod
        analysis_mod.settings.PER_ITEM_MODEL_JUDGING = False

    if args.runs < 2:
        print("至少跑 2 次才有极差")
        return 1

    jd_text = JD
    resume_text = RESUME
    if args.jd_file:
        jd_text = Path(args.jd_file).read_text(encoding="utf-8")
    if args.resume_file:
        resume_text = Path(args.resume_file).read_text(encoding="utf-8")

    db = SessionLocal()
    try:
        user = db.query(User).filter(User.username == "admin").first()
        if user is None:
            print("找不到 admin 用户")
            return 1
        index = load_index(db, with_vectors=False)

        runs: List[Dict[str, Any]] = []
        for i in range(args.runs):
            print(f"--- 第 {i + 1}/{args.runs} 次 ---", flush=True)
            r = _one_run(
                jd_text, resume_text, index,
                args.snapshot, not args.no_snapshot_write,
                args.with_stability and not args.no_stability,
                args.cache,
            )
            runs.append(r)
            print(
                f"    分数={r['score']} 覆盖度={r['coverage']} "
                f"要求集={r['requirement_count']} 条 "
                f"证据={r['evidence_count']} 条 "
                f"耗时={r['elapsed_seconds']}s 调用={r['llm_calls']} "
                f"内建自估={r['in_run_range']}",
                flush=True,
            )

        report = analyse(runs)
        report["逐次"] = runs

        print("\n=== 真值极差 ===")
        print(f"分数序列    = {report['scores']}")
        print(f"真值极差    = {report['真值极差']}")
        print(f"复算分极差  = {report['复算分极差']}")
        print(f"内建自估    = {report['内建自估极差']}（均值 {report['内建自估均值']}）")
        print(f"自估/真值   = {report['自估与真值的比']}")
        print(f"单个输入达标 = {report['门槛达标']}（阈值 8）")
        print("\n=== 归因 ===")
        for k, v in report["归因"].items():
            print(f"  {k}: {v}")
        if report["翻转明细"]:
            print("\n=== 跳变的条目 ===")
            for f in report["翻转明细"]:
                variants = " | ".join(
                    f"{v['state']}/{v['score']}（第 {','.join(map(str, v['runs']))} 次）"
                    for v in f["variants"]
                )
                print(f"  {f['req_code']} {f['text'][:28]} → {variants}")

        if args.out:
            Path(args.out).parent.mkdir(parents=True, exist_ok=True)
            with open(args.out, "w", encoding="utf-8") as f:
                json.dump(report, f, ensure_ascii=False, indent=2)
            print(f"\n报告已写入 {args.out}")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())
