"""判定包 —— 20 组「逐条判定 + 证据 + 理由 + 疑点」的人工走查材料 ✓ ✓

## 这是干什么的 ✓ ✓

PRD §上线门槛第 5 条：「**判定结果抽查 20 组**」✓ ✓。
主理人（U2）要拿着这个包走一遍：看**每条要求**判成什么、凭什么判的、
**哪几条看着可疑** ✓ ✓。

⚠️ **这个包是「问号清单」，不是「成绩单」** ✓ ✓ ——
它的目的是让人**挑毛病** ✓ ✓。所以它必须包含：
- 逐条的要求原文、状态、分数 ✓ ✓
- 判定**引用的证据原文**（能翻回简历核对）✓ ✓
- 模型的**理由**与**缺失项** ✓ ✓
- **疑点清单** —— 自动挑出来的「最值得人看一眼」的那些条 ✓ ✓

## 疑点是怎么挑的 ✓ ✓

| 疑点类型 | 判据 |
|---|---|
| `门槛冲突` | 要求里有门槛项（学历/年限），门槛状态不通过 |
| `must 未命中` | must 级要求判「简历未证明」⇒ 核心要求缺了 |
| `低分 must` | must 级要求只判 0/1 分 ⇒ 分数被拉低 |
| `冲突标记` | 判定层认为 JD 内部矛盾（`conflict=True`）|
| `无证据支撑` | 判「满足」但一条证据都没引用 ⇒ 可能是空口判的 |
| `覆盖度贴线` | 覆盖度在 0.60–0.70 ⇒ 差一点点就不出分 ⇒ 边界样本 |

## 用法 ✓ ✓

```bash
.venv/Scripts/python.exe exp/make_judgement_pack.py \\
    --manifest exp/samples/manifest_anchor50.json \\
    --runs-dir <跑批输出目录> --limit 20 \\
    --out-dir exp/packs
```

⚠️ **零模型调用也能跑** ✓ ✓ —— 上游（结构化 + 抽证）命中缓存 ⇒
判定层走纯计算 ⇒ 每组约 5 秒 ✓ ✓。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Any, Dict, List

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.db.database import SessionLocal  # noqa: E402
from app.services.vocabulary_loader import load_index  # noqa: E402

STATE_ORDER = {"满足": 3, "部分满足": 2, "简历未证明": 1}


def _safe(name: str) -> str:
    return "".join(("-" if ch in '/\\:*?"<>|' else ch) for ch in name).strip(". ")


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def run_group(name: str, jd_text: str, resume_text: str, index) -> Dict[str, Any]:
    """跑一遍产品 ⇒ 把**判定细节**全挖出来 ✓ ✓

    ⚠️ **零模型调用** ✓ ✓ —— 上游走缓存（`input_cache`）✓ ✓，
    判定层走纯计算（口径 ③）✓ ✓ ⇒ 这次跑的是**生产口径** ✓ ✓。
    """
    from app.services.analysis import run_analysis, resume_hash
    from app.services.input_cache import (
        load_jd_requirements,
        load_resume_evidences,
    )
    from app.services.structuring import jd_hash, StructuredRequirement
    from app.services.llm import LLMClient

    s = SessionLocal()
    try:
        stored_req = load_jd_requirements(s, jd_hash(jd_text))
        stored_ev = load_resume_evidences(s, resume_hash(resume_text))
    finally:
        s.close()

    llm = LLMClient()
    started = time.monotonic()
    result = run_analysis(
        jd_text=jd_text,
        resume_text=resume_text,
        llm=llm,
        index=index,
        alpha=0.0,
        band_thresholds={"优秀": 80, "良好": 60, "一般": 40, "不匹配": 0},
        band_enabled=True,
        stability_enabled=False,
        stored_requirements=stored_req,
        stored_evidences=stored_ev,
    )
    elapsed = time.monotonic() - started

    evidences = {e.ev_code: e for e in (result.evidences or [])}
    requirements = {r.req_code: r for r in (result.requirements or [])}

    rows: List[Dict[str, Any]] = []
    doubts: List[Dict[str, Any]] = []
    for j in result.judgements:
        req = requirements.get(j.req_code)
        level = getattr(req, "level", "") or ""
        cited = []
        for code in (j.cited_ev or []):
            ev = evidences.get(code)
            cited.append({
                "ev_code": code,
                "quote": (ev.raw_quote if ev else "")[:120],
                "source": (getattr(ev, "source", "") or ""),
            })
        row = {
            "req_code": j.req_code,
            "text": getattr(req, "text", "") or "",
            "level": level,
            "state": j.state,
            "score": j.score,
            "gate_state": j.gate_state,
            "gate_reason": j.gate_reason,
            "conflict": bool(getattr(j, "conflict", False)),
            "cited": cited,
            "reason": j.reason,
            "missing": j.missing,
            "hit_signal_count": getattr(j, "hit_signal_count", 0),
        }
        rows.append(row)

        # ---- 疑点挑选 ✓ ✓
        tag = None
        if row["conflict"]:
            tag = "冲突标记"
        elif row["gate_state"] and row["gate_state"] != "通过":
            tag = "门槛冲突"
        elif level == "must" and j.state == "简历未证明":
            tag = "must 未命中"
        elif level == "must" and (j.score or 0) <= 1:
            tag = "低分 must"
        elif j.state == "满足" and not cited:
            tag = "无证据支撑"
        if tag:
            doubts.append({"req_code": j.req_code, "type": tag, "text": row["text"]})

    coverage = getattr(result.aggregate, "coverage", None) if result.aggregate else None
    if coverage is not None and 0.60 <= coverage <= 0.70:
        doubts.append({
            "req_code": "-", "type": "覆盖度贴线",
            "text": f"覆盖度 {coverage:.3f} ⇒ 差一点点就不出分（门槛 0.60）",
        })

    return {
        "name": name,
        "score": getattr(result.aggregate, "score", None) if result.aggregate else None,
        "coverage": coverage,
        "band": result.band,
        "requirement_count": len(rows),
        "evidence_count": len(evidences),
        "rows": rows,
        "doubts": doubts,
        "notes": list(result.notes or []),
        "elapsed_seconds": round(elapsed, 2),
        "llm_calls": getattr(llm, "meter", None).calls if getattr(llm, "meter", None) else 0,
    }


def render_markdown(pack: List[Dict[str, Any]], jd_map: Dict[str, str],
                    resume_map: Dict[str, str]) -> str:
    out: List[str] = []
    out.append("# 判定包 —— 20 组逐条判定走查材料\n")
    out.append("> 用途：人工走查（U2）。看每条判成什么、凭什么、哪几条可疑。\n")
    out.append("> ⚠️ 这是**问号清单**，不是成绩单 —— 目的是挑毛病。\n")

    total_doubts = sum(len(g["doubts"]) for g in pack)
    out.append(f"\n**组数 {len(pack)} ｜ 疑点合计 {total_doubts} 条**\n")

    out.append("\n## 疑点总表\n")
    out.append("| 组 | 分数 | 覆盖度 | 疑点数 | 疑点类型 |")
    out.append("|---|---|---|---|---|")
    for g in pack:
        types = "、".join(sorted({d["type"] for d in g["doubts"]})) or "—"
        out.append(
            f"| {g['name']} | "
            f"{('%.2f' % g['score']) if g['score'] is not None else '不出分'} | "
            f"{('%.3f' % g['coverage']) if g['coverage'] is not None else '—'} | "
            f"{len(g['doubts'])} | {types} |")

    for g in pack:
        out.append(f"\n\n---\n\n## {g['name']}\n")
        out.append(f"- JD：`{jd_map.get(g['name'], '?')}`")
        out.append(f"- 简历：`{resume_map.get(g['name'], '?')}`")
        out.append(
            f"- 分数：**{('%.2f' % g['score']) if g['score'] is not None else '不出分（覆盖度不足）'}**"
            f" ｜ 覆盖度 {('%.3f' % g['coverage']) if g['coverage'] is not None else '—'}"
            f" ｜ 档位 {g['band'] or '—'}"
            f" ｜ 要求 {g['requirement_count']} 条 ｜ 证据 {g['evidence_count']} 条")
        out.append(f"- 耗时 {g['elapsed_seconds']}s ｜ 模型调用 {g['llm_calls']}")

        if g["doubts"]:
            out.append("\n### ⚠️ 疑点清单\n")
            for d in g["doubts"]:
                out.append(f"- **[{d['type']}]** `{d['req_code']}` {d['text']}")

        out.append("\n### 逐条判定\n")
        out.append("| # | 要求 | 级别 | 状态 | 分数 | 引用的证据 | 理由 | 疑点 |")
        out.append("|---|---|---|---|---|---|---|---|")
        for r in g["rows"]:
            cited = "<br>".join(
                f"`{c['ev_code']}` {c['quote']}" for c in r["cited"]) or "—"
            reason = (r["reason"] or "").replace("|", "／")
            if r["missing"]:
                reason = (reason + "｜缺：" + r["missing"]).replace("|", "／")
            flags = []
            if r["conflict"]:
                flags.append("冲突")
            if r["gate_state"] and r["gate_state"] != "通过":
                flags.append(r["gate_state"])
            out.append(
                f"| {r['req_code']} | {r['text'][:60]} | {r['level'] or '—'} | "
                f"{r['state']} | {r['score'] if r['score'] is not None else '—'} | "
                f"{cited} | {reason} | {'、'.join(flags) or '—'} |")
    return "\n".join(out)


def main() -> None:
    ap = argparse.ArgumentParser(description="判定包生成器")
    ap.add_argument("--manifest",
                    default=os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                         "samples", "manifest_anchor50.json"))
    ap.add_argument("--runs-dir", default="", help="已有跑批结果目录（可选，只用来挑组）")
    ap.add_argument("--limit", type=int, default=20)
    ap.add_argument("--out-dir", default=os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "packs"))
    ap.add_argument("--model", action="store_true",
                    help="走模型路径（逐项独立调模型）⇒ 慢且吃配额；"
                         "默认走纯计算路径（分数与模型路径逐位相同 ✓ ✓）")
    args = ap.parse_args()

    if not args.model:
        # ⚠️ **默认走纯计算路径** ✓ ✓ ——
        # 口径 ③：档位与分数按**候选集**落 ⇒ 两条路径**逐位同分** ✓ ✓
        # ⇒ 走查包不需要为每组付 20 次模型调用 ✓ ✓
        from app.services import analysis as analysis_mod
        analysis_mod.settings.PER_ITEM_MODEL_JUDGING = False
        print("判定层：纯计算路径（口径 ③ ⇒ 与模型路径同分）✓ ✓")

    manifest_path = Path(args.manifest)
    manifest = json.load(open(manifest_path, encoding="utf-8"))
    manifest_dir = manifest_path.parent
    items = manifest["inputs"]

    jd_map: Dict[str, str] = {}
    resume_map: Dict[str, str] = {}
    for it in items:
        jd_map[it["name"]] = it["jd"]
        resume_map[it["name"]] = it["resume"]

    # ⚠️ **选组规则** ✓ ✓ ——
    # 有分的组先出（人要看的是**判了什么**）✓ ✓；
    # 剩下的名额给没出分的组（人要看的是**为什么不出分**）✓ ✓。
    scored, unscored = [], []
    for it in items:
        path = Path(args.runs_dir) / f"{_safe(it['name'])}.json" if args.runs_dir else None
        if path and path.exists():
            data = json.load(open(path, encoding="utf-8"))
            run = (data.get("逐次") or [{}])[0]
            (scored if run.get("score") is not None else unscored).append(it)
        else:
            unscored.append(it)
    picked = (scored + unscored)[: args.limit]

    index = load_index(SessionLocal(), with_vectors=False)
    pack: List[Dict[str, Any]] = []
    for it in picked:
        name = it["name"]
        jd_text = _read((manifest_dir / it["jd"]).resolve())
        resume_text = _read((manifest_dir / it["resume"]).resolve())
        print(f"[{name}] 跑判定 …", flush=True)
        g = run_group(name, jd_text, resume_text, index)
        pack.append(g)
        print(f"  分数={g['score']} 覆盖={g['coverage']} "
              f"疑点={len(g['doubts'])} 耗时={g['elapsed_seconds']}s", flush=True)

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d")
    json_path = out_dir / f"判定包_{stamp}.json"
    md_path = out_dir / f"判定包_{stamp}.md"
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(pack, f, ensure_ascii=False, indent=2)
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(render_markdown(pack, jd_map, resume_map))
    print(f"\n已写出:\n  {md_path}\n  {json_path}")


if __name__ == "__main__":
    main()
