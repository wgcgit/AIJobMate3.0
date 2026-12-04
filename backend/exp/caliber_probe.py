"""口径 ① 探针 —— **未对齐分支偏松**到底有多松，量出来

## 这条口径是什么 ✓ ✓

`docs/V3.1-交付状态.md` §「V3.1 收尾时明确留下的」**①**：

> **未对齐分支偏松** —— 挂不上词表时细项是「要求原文派生短语」，
> 同一条要求同一段证据，**挂上词表判部分满足/2、挂不上判满足/4（差一档）**

⇒ ⇒ **两条分支给同一条要求两把不同的尺子** ✓ ✗
⇒ ⇒ 而「哪把才是对的尺子」**要靠人工标注来定**（门槛 1 的双人标注）⇒ 那是主理人的活 ✓ ✗。

## 本脚本量的是什么 ✓ ✓

⚠️ **量「量级」，不量「对错」** ✓ ✓ —— 因为「对错」要人标签，本脚本量不出来 ✓ ✗。
⇒ 量三件事：
1. **两把尺子各管多少条**（挂上词表的多少条 / 挂不上的多少条）✓ ✓
2. **换尺子会动多少条要求的状态与分数** ✓ ✓
3. **换尺子每组分数动多少**（三个选项各出一张分）✓ ✓

⇒ ⇒ 主理人拿到的是「**这个决定值多少钱**」⇒ 决定轻的就快点拍 ✓ ✓；
⇒ ⇒ 决定重的就值得等 U1 的标注一起拍 ✓ ✓。

## 三个选项 ✓ ✓

| 选项 | 含义 | 改哪一批要求 |
|---|---|---|
| **现状 (c)** | 保持现在的两把尺子 | —— |
| **(a)** | **挂不上的也用词表细项** | 未对齐的那批 |
| **(b)** | **挂上了的改用派生短语** | 已对齐的那批 |

## 零模型调用 ✓ ✓

上游（结构化 + 抽证）**走缓存**（`model_input_cache`）⇒ **零调用** ✓ ✓
⇒ 对齐与判定**本来就是纯计算** ⇒ 换尺子也只是纯计算 ✓ ✓
⇒ ⇒ **不动任何库、不改任何基线** ✓ ✓ —— 只出一张表 ✓ ✓。

## 用法 ✓ ✓

```bash
cd backend
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/caliber_probe.py \\
  --manifest exp/samples/manifest_anchor50.json --limit 10
```

⚠️ **没有缓存的组会被跳过** ⇒ 报告会明说跳了几组 ✓ ✓（不猜、不补跑 ✓ ✗）。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.db.database import SessionLocal  # noqa: E402
from app.models.user import User  # noqa: E402
from app.services import alignment as alignment_mod  # noqa: E402
from app.services import analysis as analysis_mod  # noqa: E402
from app.services.scoring import JudgementResult, aggregate  # noqa: E402
from app.services.vocabulary_loader import load_index  # noqa: E402


def _read(path: str) -> str:
    return Path(path).read_text(encoding="utf-8")


def _resolve(manifest_dir: Path, path: str) -> str:
    p = Path(path)
    if p.is_absolute():
        return str(p)
    return str((manifest_dir / p).resolve())


class _Probe:
    """一次跑完，把三个选项的每条判定与每组分数都截下来 ✓ ✓。

    ⚠️ **不重写整条链** ✓ ✓ —— 只在三个接缝上包一层：
    ① `align_requirements` ⇒ 拿到「谁挂上了、挂到了哪个标签、挂之前的能力名是什么」
    ② `judge_requirement` ⇒ 拿到「同一份证据下，换一把尺子会判成什么」
    ③ `aggregate` ⇒ 拿到「用换过的状态重新聚合，分数是多少」

    ⇒ ⇒ **原实现一行没改**（跑的是真链路 ✓ ✓）⇒ 结论可信 ✓ ✓。
    """

    def __init__(self) -> None:
        self.pre_capability: Dict[str, Optional[str]] = {}
        self.aligned: Dict[str, bool] = {}
        self.best_tag_id: Dict[str, Optional[int]] = {}
        self.alt: Dict[str, Dict[str, Tuple[str, Optional[int]]]] = {}
        self.actual: Dict[str, Tuple[str, Optional[int]]] = {}
        self.is_gate: Dict[str, bool] = {}
        self.unaligned_detail: List[Dict[str, Any]] = []
        self.last_agg_inputs: Optional[Tuple[List[JudgementResult], List[float], List[str]]] = None

    # ---- ① 对齐 ----
    def wrap_align(self, orig):
        def wrapper(requirements, index, *a, **kw):
            for r in requirements:
                self.pre_capability[r.req_code] = r.capability
            result = orig(requirements, index, *a, **kw)
            # ⚠️ `aligned` 是**计数**、`unaligned` 才是 req_code 列表 ✓ ✓
            unaligned_set = set(result.unaligned or [])
            for r in requirements:
                self.aligned[r.req_code] = r.req_code not in unaligned_set
                trace = (result.traces or {}).get(r.req_code) or {}
                cands = trace.get("candidates") or []
                self.best_tag_id[r.req_code] = (
                    cands[0].get("tag_id") if cands else None
                )
                if r.req_code in unaligned_set:
                    self.unaligned_detail.append({
                        "req_code": r.req_code,
                        "text": r.text,
                        "capability": r.capability,
                        "family_id": r.family_id,
                        "候选数": len(cands),
                        "候选": [(c.get("tag_id"), c.get("tag_name"), c.get("score"))
                                for c in cands[:3]],
                        "检索备注": trace.get("notes") or [],
                        "族内共": trace.get("total_in_family"),
                        "表内共": trace.get("total_in_table"),
                    })
            return result

        return wrapper

    # ---- ② 判定 ----
    def wrap_judge(self, orig):
        def wrapper(requirement, evidences, *a, **kw):
            out = orig(requirement, evidences, *a, **kw)
            self.actual[requirement.req_code] = (out.state, out.score)
            self.is_gate[requirement.req_code] = bool(getattr(requirement, "is_gate", False))
            self.alt[requirement.req_code] = self._alternatives(
                requirement, evidences, orig, a, kw
            )
            return out

        return wrapper

    def _alternatives(self, requirement, evidences, orig, args, kwargs):
        """换一把尺子再判一次 ⇒ **(状态, 分数)** ✓ ✓。"""
        res: Dict[str, Tuple[str, Optional[int]]] = {}
        old_signals = requirement.signals
        old_cap = requirement.capability

        # **(a) 挂不上的也用词表细项** ⇒ 只改未对齐的那批 ✓ ✓
        if not self.aligned.get(requirement.req_code, False):
            tag_id = self.best_tag_id.get(requirement.req_code)
            if tag_id:
                sigs = alignment_mod._signals_of(self._index, tag_id)
                if sigs:
                    requirement.signals = sigs
                    out = orig(requirement, evidences, *args, **kwargs)
                    res["a"] = (out.state, out.score)
                    requirement.signals = old_signals

        # **(b) 挂上了的改用派生短语** ⇒ 只改已对齐的那批 ✓ ✓
        if self.aligned.get(requirement.req_code, False):
            sigs = alignment_mod._fallback_signals(requirement)
            if sigs:
                requirement.signals = sigs
                requirement.capability = self.pre_capability.get(requirement.req_code)
                out = orig(requirement, evidences, *args, **kwargs)
                res["b"] = (out.state, out.score)
                requirement.signals = old_signals
                requirement.capability = old_cap

        return res

    # ---- ③ 聚合 ----
    def wrap_aggregate(self, orig):
        def wrapper(results, weights, levels, *a, **kw):
            self.last_agg_inputs = (results, weights, levels)
            return orig(results, weights, levels, *a, **kw)

        return wrapper

    def rescore(self, option: str) -> Optional[float]:
        """用某个选项的状态重新聚合 ⇒ **分数** ✓ ✓。"""
        if not self.last_agg_inputs:
            return None
        results, weights, levels = self.last_agg_inputs
        new_results = []
        for r in results:
            alt = self.alt.get(r.req_code, {}).get(option)
            if alt is None:
                new_results.append(r)
            else:
                new_results.append(JudgementResult(
                    req_code=r.req_code, level=r.level, weight=r.weight,
                    state=alt[0], score=alt[1],
                    gate_state=r.gate_state, is_gate=r.is_gate,
                ))
        agg = aggregate(new_results, weights, levels, coverage_floor=0.60)
        return agg.score


def main() -> int:
    ap = argparse.ArgumentParser(description="口径 ①（未对齐分支偏松）的量级探针")
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()

    analysis_mod.settings.PER_ITEM_MODEL_JUDGING = False  # 纯计算路径 ⇒ 零模型调用

    manifest = json.loads(_read(args.manifest))
    manifest_dir = Path(args.manifest).resolve().parent
    inputs = manifest["inputs"][: args.limit] if args.limit else manifest["inputs"]

    db = SessionLocal()
    try:
        user = db.query(User).filter(User.username == "admin").first()
        index = load_index(db, with_vectors=False)
    finally:
        db.close()

    from app.services.llm import LLMClient
    from app.services.analysis import run_analysis
    from app.services.input_cache import load_jd_requirements, load_resume_evidences
    from app.services.structuring import jd_hash
    from app.services.analysis import resume_hash

    orig_align = analysis_mod.align_requirements
    orig_judge = analysis_mod.judge_requirement
    orig_agg = analysis_mod.aggregate

    rows: List[Dict[str, Any]] = []
    skipped: List[str] = []
    all_unaligned: List[Dict[str, Any]] = []

    for item in inputs:
        name = item["name"]
        jd_text = _read(_resolve(manifest_dir, item["jd"]))
        cv_text = _read(_resolve(manifest_dir, item["resume"]))

        s = SessionLocal()
        try:
            reqs = load_jd_requirements(s, jd_hash(jd_text))
            evs = load_resume_evidences(s, resume_hash(cv_text))
        finally:
            s.close()
        if not reqs or not evs:
            skipped.append(name)
            continue

        probe = _Probe()
        probe._index = index  # 供 `_signals_of` 用
        analysis_mod.align_requirements = probe.wrap_align(orig_align)
        analysis_mod.judge_requirement = probe.wrap_judge(orig_judge)
        analysis_mod.aggregate = probe.wrap_aggregate(orig_agg)
        try:
            result = run_analysis(
                jd_text=jd_text, resume_text=cv_text, llm=LLMClient(),
                index=index, alpha=0.0,
                band_thresholds={"优秀": 80, "良好": 60, "一般": 40},
                band_enabled=True, stability_enabled=False,
                stored_requirements=reqs, stored_evidences=evs,
            )
        finally:
            analysis_mod.align_requirements = orig_align
            analysis_mod.judge_requirement = orig_judge
            analysis_mod.aggregate = orig_agg

        n_total = len(probe.actual)
        n_aligned = sum(1 for v in probe.aligned.values() if v)
        unaligned_codes = [rc for rc, v in probe.aligned.items() if not v]
        for d in probe.unaligned_detail:
            d["组"] = name
            all_unaligned.append(d)
        # 未对齐的那批：**有没有最佳候选**（没候选 ⇒ 选项 (a) 对它无话可说）✓ ✓
        n_un_no_cand = sum(
            1 for rc in unaligned_codes if not probe.best_tag_id.get(rc)
        )
        changed_a = sum(
            1 for rc, alts in probe.alt.items()
            if "a" in alts and alts["a"] != probe.actual.get(rc)
        )
        changed_b = sum(
            1 for rc, alts in probe.alt.items()
            if "b" in alts and alts["b"] != probe.actual.get(rc)
        )
        rows.append({
            "name": name,
            "要求数": n_total,
            "挂上词表": n_aligned,
            "挂不上（派生短语）": n_total - n_aligned,
            "未对齐里没有候选的": n_un_no_cand,
            "换(a)动过的条数": changed_a,
            "换(b)动过的条数": changed_b,
            "现状分数": result.aggregate.score if result.aggregate else None,
            "选项a分数": probe.rescore("a"),
            "选项b分数": probe.rescore("b"),
            "调用": getattr(result, "llm_calls", None),
        })
        r = rows[-1]
        print(
            f"[{name}] 要求 {r['要求数']}（词表 {r['挂上词表']} / 派生 {r['挂不上（派生短语）']}，"
            f"其中无候选 {r['未对齐里没有候选的']}）"
            f" 换(a)动 {r['换(a)动过的条数']} 条、换(b)动 {r['换(b)动过的条数']} 条"
            f" ⇒ 现状 {r['现状分数']} / a {r['选项a分数']} / b {r['选项b分数']}",
            flush=True,
        )

    out = {"rows": rows, "skipped": skipped}
    out_path = Path("D:/tmp/aijm_caliber_probe.json")
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    un_path = Path("D:/tmp/aijm_caliber_unaligned.json")
    un_path.write_text(
        json.dumps(all_unaligned, ensure_ascii=False, indent=1), encoding="utf-8"
    )

    print()
    print(f"有缓存并跑完的组：{len(rows)}　跳过的组（无缓存）：{len(skipped)}")
    if skipped:
        print(f"  跳过：{skipped}")
    tot_req = sum(r["要求数"] for r in rows)
    tot_al = sum(r["挂上词表"] for r in rows)
    tot_ca = sum(r["换(a)动过的条数"] for r in rows)
    tot_cb = sum(r["换(b)动过的条数"] for r in rows)
    tot_un_nocand = sum(r["未对齐里没有候选的"] for r in rows)
    print(f"要求总数 {tot_req}　挂上词表 {tot_al}（{tot_al / max(tot_req,1) * 100:.1f}%）"
          f"　挂不上 {tot_req - tot_al}")
    print(f"　⇒ 挂不上的那批里，**连最佳候选都没有**的：{tot_un_nocand} 条"
          f"（⇒ 选项 (a) 对它们无话可说）")
    print(f"换 (a) 会改状态/分数的：{tot_ca} 条（{tot_ca / max(tot_req,1) * 100:.1f}%）")
    print(f"换 (b) 会改状态/分数的：{tot_cb} 条（{tot_cb / max(tot_req,1) * 100:.1f}%）")
    flip_a = sum(1 for r in rows if (r["现状分数"] is None) != (r["选项a分数"] is None))
    flip_b = sum(1 for r in rows if (r["现状分数"] is None) != (r["选项b分数"] is None))
    print(f"**出分/不出分**会翻转的组：换(a) {flip_a} 组、换(b) {flip_b} 组")
    print(f"总模型调用：{sum(r['调用'] or 0 for r in rows)}")
    print(f"汇总已写入 {out_path}")
    print(f"挂不上的那批的明细已写入 {un_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
