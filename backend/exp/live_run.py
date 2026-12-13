"""真跑一次分析 —— 调真实模型，走完整链路。

跟 seed_report.py 的区别：那个用桩模型，这个用真模型。
用来验证「代码在真机上跑不跑得通」，不是用来产报告。

用法：
    PYTHONIOENCODING=utf-8 PYTHONPATH=. .venv/Scripts/python.exe exp/live_run.py

命令行开关（Task 11a）：
    --pure              走**纯计算**路径（等价于 PER_ITEM_MODEL_JUDGING=false）
    --snapshot PATH     结构化与证据抽取的结果缓存到 PATH（存在就复用）
    --no-snapshot-write 只读快照，不回写
    --no-model-detail   不打印逐项判定过程
    --out PATH          把这次跑的结果写成 JSON（做差值对比用）
    --no-band           关掉分档
    --no-stability      关掉稳定性采样

**为什么要有快照。** 结构化与证据抽取都调模型，模型每次输出都不一样，
所以两次跑的「要求集」可能不是同一份 —— 拿两次跑的分数相减，
减掉的是要求集的差异，不是代码改动的差异。
三段差值（并集口径 / 删兜底 / 模型判定）必须在**同一份输入**上量，
所以把这两步的结果缓存下来复用。
"""

import argparse
import dataclasses
import json
import os
import sys
import time
from pathlib import Path

from app.db.database import SessionLocal
from app.models.user import User
from app.services import analysis as analysis_mod
from app.services.analysis import run_analysis
from app.services.evidence import EvidenceBlock
from app.services.llm import LLMClient
from app.services.structuring import StructuredRequirement
from app.services.vocabulary_loader import load_index

JD = """高级后端工程师（交易系统）

岗位职责：
- 主导订单系统的后端架构设计与开发
- 负责核心链路的性能优化与稳定性建设
- 设计并落地 MySQL 数据库模型与索引方案

任职要求：
- 精通 Java，使用 Spring Boot / Spring Cloud 构建服务
- 熟悉 MySQL 数据库设计与性能优化，具备慢查询治理经验
- 熟悉 Redis 缓存设计，了解分布式锁
- 3 年以上以上互联网后端开发经验
- 本科及以上学历，计算机相关专业
- 具备良好的沟通与协作能力

加分项：
- 有高并发、秒杀场景经验者优先
- 熟悉 Kafka 消息队列
"""

RESUME = """张工
高级后端工程师 | 6 年经验
手机 138-0000-0000 | 邮箱 zhang@example.com

工作经历

2023.06 - 至今  某电商平台  高级后端工程师
- 主导订单系统的后端开发，使用 Java 与 Spring Boot 搭建下单链路，
  日订单量 200 万，接口 P99 从 800ms 优化到 120ms
- 负责 MySQL 分库分表改造，慢查询从 1.2 万条降到 30 条
- 引入 Redis 缓存与分布式锁，大促期间库存超卖问题解决

2020.07 - 2023.05  某科技公司  后端工程师
- 参与订单中台开发，负责接口编写与联调
- 使用 MySQL 进行数据建模，编写复杂 SQL 报表

教育背景
2016.09 - 2020.06  XX 大学  软件工程  本科

技能
Java、Spring Boot、MySQL、Redis、Git
"""


# ---------------------------------------------------------------- 快照


class InputSnapshot:
    """结构化与证据抽取结果的缓存。

    **只缓存这两步。** 它们是整条链路里仅有的两处模型输入 ——
    词表对齐、权重、判定、聚合全是纯计算。
    缓存住这两步，后面的每一次跑都在同一份要求集与同一批证据上，
    分数的差就只可能来自代码改动或判定路径。

    **要求集必须在「对齐之前」缓存。** 对齐会把 `capability` 改写成
    标签标准名，而对齐时的检索查询用的是 `retrieval_query(capability, text)` ——
    拿对齐后的要求集再对齐一次，查询词变了，标签就可能换一个，
    信号全集跟着变，快照就废了。
    """

    def __init__(self, path: str, write: bool = True):
        self.path = path
        self.write = write
        self.data = {}
        if path and os.path.exists(path):
            with open(path, "r", encoding="utf-8") as f:
                self.data = json.load(f)
        self._real_structure = analysis_mod.structure_jd
        self._real_extract = analysis_mod.extract_evidence
        self.reused = bool(self.data.get("requirements"))

    # -- 安装 / 还原
    def install(self) -> None:
        analysis_mod.structure_jd = self._structure
        analysis_mod.extract_evidence = self._extract

    def restore(self) -> None:
        analysis_mod.structure_jd = self._real_structure
        analysis_mod.extract_evidence = self._real_extract

    # -- 两个被替换的入口
    def _structure(self, jd_text, llm):
        if self.data.get("requirements"):
            reqs = [
                StructuredRequirement(**r) for r in self.data["requirements"]
            ]
            return reqs, list(self.data.get("structure_notes") or [])
        reqs, notes = self._real_structure(jd_text, llm)
        self.data["requirements"] = [dataclasses.asdict(r) for r in reqs]
        self.data["structure_notes"] = list(notes)
        return reqs, notes

    def _extract(self, resume_text, llm):
        if self.data.get("evidences"):
            evs = [EvidenceBlock(**e) for e in self.data["evidences"]]
            return evs, list(self.data.get("evidence_notes") or [])
        evs, notes = self._real_extract(resume_text, llm)
        self.data["evidences"] = [dataclasses.asdict(e) for e in evs]
        self.data["evidence_notes"] = list(notes)
        return evs, notes

    def save(self) -> None:
        if not self.path or not self.write:
            return
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(self.data, f, ensure_ascii=False, indent=2)


# ---------------------------------------------------------------- 逐项判定过程


def print_model_detail(result) -> None:
    """打印模型判定的过程 —— 桩测不出来的东西都在这儿。

    **这份打印是照着计划里的参考实现写的，但参考实现从来没被当成代码跑过**
    （照抄参考代码出过一次真 bug）。所以下面每一条取值都做了空值兜底：
    轨迹是 dict 或 None、键可能根本不存在（纯计算路径的轨迹里
    压根没有 `strict_hit` 这些键）。
    """
    print("\n=== 逐项判定过程 ===")
    disagreed = 0
    rejected_total = 0
    dropped_total = 0
    fallback_total = 0
    sampling_fallback_total = 0

    for j in result.judgements:
        trace = j.search_trace if isinstance(j.search_trace, dict) else {}
        rejected = trace.get("rejected") or []
        dropped = trace.get("dropped_signals") or []
        rejected_total += len(rejected)
        dropped_total += len(dropped)

        is_fallback = bool(trace.get("fallback_error"))
        is_sampling_fallback = bool(trace.get("sampling_fallback_error"))
        fallback_total += 1 if is_fallback else 0
        sampling_fallback_total += 1 if is_sampling_fallback else 0

        path = trace.get("judge_path") or ("model" if trace.get("accepted") is not None else "pure")
        print(f"\n[{j.req_code}] {j.state} / {j.score} 分"
              f"（判定路径：{path}）")
        if j.gate_state:
            print(f"  门槛：{j.gate_state} {j.gate_reason or ''}")
        print(f"  理由：{j.reason}")

        if is_fallback:
            print(f"  ⚠ 兜底：{trace.get('fallback_error')}")
        if is_sampling_fallback:
            print(f"  ⚠ 采样兜底：{trace.get('sampling_fallback_error')}")

        # 候选集的两个来源要分开看 —— 报告里也是分开落的。
        if trace.get("strict_hit"):
            print(f"  严格命中：{trace['strict_hit']}")
        if trace.get("similar_recall"):
            print(f"  相似召回：{trace['similar_recall']}")
        if trace.get("accepted"):
            print(f"  模型采纳：{trace['accepted']}")
        for item in trace.get("accepted_detail") or []:
            print(f"    · {item.get('ev_code')} 命中 {item.get('hit_signals')}"
                  f"｜{item.get('why') or ''}")

        for r in rejected:
            if not isinstance(r, dict):
                continue
            print(f"  ✗ 否决 {r.get('ev_code')}：{r.get('why') or r.get('reason')}"
                  + (f"（报了 {r.get('hit_signals')}）" if r.get("hit_signals") else ""))
        for d in dropped:
            if not isinstance(d, dict):
                continue
            print(f"  ✗ 丢掉信号 {d.get('signal')}（{d.get('ev_code')}）：{d.get('reason')}")

        if "hit_signal_count" in trace:
            print(f"  命中信号数（锚定表口径）：{trace.get('hit_signal_count')}"
                  f"；纯计算路径命中数：{trace.get('pure_hit_count')}")
        if trace.get("model_reasoning"):
            print(f"  模型推理：{trace['model_reasoning']}")
        if trace.get("model_reasoning_withheld"):
            print(f"  ⚠ 模型推理被禁词守卫拦下：{trace.get('model_reasoning_blocked_terms')}")

        if trace.get("agreed") is False:
            disagreed += 1
            print(f"  ⚠ 对账不一致：模型说 {trace.get('model_verdict')}/"
                  f"{trace.get('model_score')}，锚定表算 {trace.get('canonical_state')}/"
                  f"{trace.get('canonical_score')}")
        elif trace.get("agreed") is True:
            print(f"  对账一致：{trace.get('model_verdict')}/{trace.get('model_score')}")

    print(f"\n  共 {len(result.judgements)} 条；对账不一致 {disagreed} 条；"
          f"模型否决证据 {rejected_total} 条；丢掉信号 {dropped_total} 条；"
          f"兜底条目 {fallback_total} 条；采样兜底条目 {sampling_fallback_total} 条")


# ---------------------------------------------------------------- 结果导出


def raw_score(result) -> float:
    """复算内部加权分。

    **覆盖度低于 0.60 时 `aggregate.score` 是 None**（PRD §聚合与护栏第 2 条：
    只给矩阵，不出分数）。但聚合函数内部把分数**算出来**了，只是不对外输出。
    做三段差值时需要可比的数字，所以在这里按同一条公式复算一遍：

        S = 100 × Σ_{i∈J} w_i·(s_i−1)/4 / Σ_{i∈J} w_i

    J = 已判定的项（state != 「简历未证明」）。
    """
    judged = [
        (w, j.score)
        for w, j in zip(result.weights, result.judgements)
        if j.state != "简历未证明"
    ]
    denom = sum(w for w, _ in judged)
    if denom <= 0:
        return 0.0
    acc = sum(w * ((s - 1) / 4.0) for w, s in judged if s is not None)
    return 100.0 * acc / denom


def dump_result(result, llm, elapsed: float, path: str) -> None:
    """把结果写成 JSON —— 做差值对比要靠它，不能靠肉眼看。"""
    meter = getattr(llm, "meter", None)
    payload = {
        "score": result.aggregate.score if result.aggregate else None,
        "raw_score": raw_score(result),
        "coverage": result.aggregate.coverage if result.aggregate else None,
        "coverage_insufficient": (
            result.aggregate.coverage_insufficient if result.aggregate else None
        ),
        "gate_conclusion": (
            result.aggregate.gate_conclusion if result.aggregate else None
        ),
        "band": result.band,
        "band_enabled": result.band_enabled,
        "degraded": result.degraded,
        "high_cost": result.high_cost,
        "llm_calls": result.llm_calls,
        "meter": meter.to_dict() if meter else None,
        "elapsed_seconds": round(elapsed, 2),
        "requirement_count": len(result.requirements),
        "requirement_set_hash": result.requirement_set_hash,
        "weights": list(result.weights),
        "levels": [r.level for r in result.requirements],
        "notes": list(result.notes),
        "judgements": [],
    }
    for idx, j in enumerate(result.judgements):
        trace = j.search_trace if isinstance(j.search_trace, dict) else {}
        payload["judgements"].append({
            "req_code": j.req_code,
            "text": next(
                (r.text for r in result.requirements if r.req_code == j.req_code),
                "",
            ),
            "weight": result.weights[idx] if idx < len(result.weights) else None,
            "state": j.state,
            "score": j.score,
            "gate_state": j.gate_state,
            "hit_signal_count": j.hit_signal_count,
            "trace_hit_count": trace.get("hit_signal_count"),
            "pure_hit_count": trace.get("pure_hit_count"),
            "judge_path": trace.get("judge_path"),
            "fallback_error": trace.get("fallback_error"),
            "sampling_fallback_error": trace.get("sampling_fallback_error"),
            "accepted": trace.get("accepted"),
            "rejected": trace.get("rejected"),
            "dropped_signals": trace.get("dropped_signals"),
            "model_verdict": trace.get("model_verdict"),
            "model_score": trace.get("model_score"),
            "canonical_state": trace.get("canonical_state"),
            "canonical_score": trace.get("canonical_score"),
            "agreed": trace.get("agreed"),
        })
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)


# ---------------------------------------------------------------- 主流程


def main() -> int:
    parser = argparse.ArgumentParser(description="真跑一次分析")
    parser.add_argument("--pure", action="store_true",
                        help="走纯计算路径（等价 PER_ITEM_MODEL_JUDGING=false）")
    parser.add_argument("--snapshot", default="",
                        help="结构化与证据抽取结果的缓存文件")
    parser.add_argument("--no-snapshot-write", action="store_true",
                        help="只读快照，不回写")
    parser.add_argument("--no-model-detail", action="store_true",
                        help="不打印逐项判定过程")
    parser.add_argument("--out", default="", help="把结果写成 JSON")
    parser.add_argument("--no-band", action="store_true", help="关掉分档")
    parser.add_argument("--no-stability", action="store_true",
                        help="关掉稳定性采样")
    args = parser.parse_args()

    if args.pure:
        # 直接改 settings 对象 —— 它在 `run_analysis` 里是**调用时**读的。
        analysis_mod.settings.PER_ITEM_MODEL_JUDGING = False

    db = SessionLocal()
    snapshot = None
    try:
        user = db.query(User).filter(User.username == "admin").first()
        if user is None:
            print("找不到 admin 用户")
            return 1

        index = load_index(db, with_vectors=False)
        llm = LLMClient()

        if args.snapshot:
            snapshot = InputSnapshot(args.snapshot, write=not args.no_snapshot_write)
            snapshot.install()
            print(f"快照：{args.snapshot}"
                  f"（{'复用' if snapshot.reused else '新建'}）")

        def progress(stage, done, total, msg=""):
            print(f"  [{stage}] {done}/{total} {msg}")

        started = time.monotonic()
        result = run_analysis(
            jd_text=JD,
            resume_text=RESUME,
            llm=llm,
            index=index,
            alpha=0.0,
            band_thresholds={"优秀": 80, "良好": 60, "一般": 40},
            band_enabled=not args.no_band,
            stability_enabled=not args.no_stability,
            progress=progress,
        )
        elapsed = time.monotonic() - started

        print("\n=== 结果 ===")
        print(f"分数    = {result.aggregate.score}")
        print(f"覆盖度  = {result.aggregate.coverage}")
        print(f"档位    = {result.band}")
        print(f"降级    = {result.degraded}")
        print(f"high_cost = {result.high_cost}")
        print(f"耗时    = {elapsed:.1f} 秒")
        print(f"调用数  = {llm.meter.to_dict()}")
        print("\n=== 判定 ===")
        for j in result.judgements:
            print(f"  {j.req_code} {j.state:8s} score={j.score} :: {j.reason}")
        if not args.no_model_detail:
            print_model_detail(result)
        print("\n=== 备注 ===")
        for n in result.notes:
            print(f"  - {n}")

        if args.out:
            dump_result(result, llm, elapsed, args.out)
            print(f"\n结果已写入 {args.out}")
        return 0
    finally:
        if snapshot is not None:
            snapshot.save()
            snapshot.restore()
        db.close()


if __name__ == "__main__":
    sys.exit(main())
