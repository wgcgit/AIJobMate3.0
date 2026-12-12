"""波 2 Task 4 翻转审计 —— 年限验真通道（开）vs 备份基线（关）。

## 干什么 ✓ ✓

对照两份探针产物（旧 = 备份目录，新 = 跑完真探针后的权威产物），
对 1215 条要求逐条比对 `(state, score, tag_id)`，翻转的分成三类：

- **upgrade** —— 档位上调（满足/5 > 满足/4 > 满足/3 > 部分/2 > 部分/1 > 未证明）；
- **downgrade** —— 档位下调；
- **挂靠变化** —— 状态/分数没动、挂靠标签变了（年限通道不碰对齐，预期 0，
  非 0 说明有别的东西在动，必须查）。

## 真杀假深查 ✓ ✓（零模型）

年限通道改的是「N 年以上」类要求的判定，翻转要不要采纳取决于
**每条 downgrade 是否「真杀假」**（简历年限真的不够才降）、每条 upgrade 依据是否真成立。
探针产物没带年限轨迹 ⇒ 本脚本对**翻转涉及的组**做一次重放（走 `model_input_cache`
+ `PER_ITEM_MODEL_JUDGING=False` ⇒ **零模型调用**）：

1. 开关**关**重放 ⇒ 与旧产物逐位比对（对照本 → 必须 0 偏差，否则打印 ⚠️）；
2. 开关**开**重放 ⇒ 与新产物逐位比对（重放忠实性 → 必须 0 偏差）；
   然后为每条翻转取：`search_trace["year_verify"]` 轨迹行、
   候选集里的工作经历块（ev_code / 起止年 / 角色 / 原文摘录 / 命中信号）、
   新 reason 与引用、简历文件路径 —— 供人工逐条核简历原文。

## 用法 ✓ ✓

```bash
cd backend
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/flip_audit_wave2.py \
    --old /d/tmp/aijm_caliber_b4_backup --out /d/tmp/wave2_flip_t1.json
```

`--new` 缺省 = `%TEMP%/aijm_caliber`（真探针的权威产物）。
**不写库、不改任何基线**；产物 JSON 落 `--out` 指定路径（探针纪律：不进仓库）。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.core.config import settings  # noqa: E402
from app.db.database import SessionLocal  # noqa: E402
from app.services import analysis as analysis_mod  # noqa: E402
from app.services.judging import matcher_hit_signals  # noqa: E402
from app.services.llm import LLMClient  # noqa: E402
from app.services.input_cache import load_jd_requirements, load_resume_evidences  # noqa: E402
from app.services.structuring import jd_hash  # noqa: E402
from app.services.analysis import resume_hash  # noqa: E402
from app.services.vocabulary_loader import load_index  # noqa: E402
from app.services.year_verify import parse_min_years  # noqa: E402

#: 档位序 —— 只用于分类 upgrade/downgrade，不参与任何判定。
_RANK: Dict[str, Dict[Optional[int], float]] = {
    "满足": {5: 5.0, 4: 4.0, 3: 3.0},
    "部分满足": {2: 2.0, 1: 1.0},
    "简历未证明": {None: 0.0},
}


def _rank(state: str, score: Optional[int]) -> float:
    tab = _RANK.get(state)
    if tab is None:
        return -1.0  # 未知状态 ⇒ 调用方按「其他」处理
    return tab.get(score, 2.5)  # 状态对、分数怪 ⇒ 落中间并标出


def _load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _key_rows(reqs: List[Dict[str, Any]]):
    return {(r["组"], r["req_code"]): r for r in reqs}


def _resolve(manifest_dir: Path, path: str) -> str:
    p = Path(path)
    if p.is_absolute():
        return str(p)
    return str((manifest_dir / p).resolve())


def _replay_group(jd_text: str, cv_text: str, index,
                  year_verify_on: bool) -> List[Any]:
    """按探针同款输入重放一个组的判定链 ⇒ `result.judgements`。

    开关经参数临时拨动（进程本地 settings 单例），跑完恢复，
    不污染同进程后续重放。
    """
    s = SessionLocal()
    try:
        reqs = load_jd_requirements(s, jd_hash(jd_text))
        evs = load_resume_evidences(s, resume_hash(cv_text))
    finally:
        s.close()
    old_switch = settings.YEAR_VERIFY_ENABLED
    settings.YEAR_VERIFY_ENABLED = year_verify_on
    try:
        result = analysis_mod.run_analysis(
            jd_text=jd_text, resume_text=cv_text, llm=LLMClient(),
            index=index, alpha=0.0,
            band_thresholds={"优秀": 80, "良好": 60, "一般": 40},
            band_enabled=True, stability_enabled=False,
            stored_requirements=reqs, stored_evidences=evs,
        )
    finally:
        settings.YEAR_VERIFY_ENABLED = old_switch
    return reqs, evs, result


def main() -> int:
    ap = argparse.ArgumentParser(description="波2 Task4 年限通道翻转审计（零模型）")
    here = os.path.dirname(os.path.abspath(__file__))
    manifest_path = os.path.join(here, "samples", "manifest_anchor50.json")
    ap.add_argument("--manifest", default=manifest_path)
    ap.add_argument("--old", required=True, help="备份基线目录（探针产物四件套）")
    ap.add_argument("--new", default=os.path.join(
        tempfile.gettempdir(), "aijm_caliber"), help="新产物目录（缺省 %TEMP%/aijm_caliber）")
    ap.add_argument("--out", required=True, help="审计 JSON 落盘路径（不进仓库）")
    args = ap.parse_args()

    old_dir, new_dir = Path(args.old), Path(args.new)
    old_rows = _key_rows(_load(old_dir / "aijm_caliber_reqs.json"))
    new_rows = _key_rows(_load(new_dir / "aijm_caliber_reqs.json"))
    if len(old_rows) != len(new_rows):
        print(f"⚠️ 条数不一致：旧 {len(old_rows)} vs 新 {len(new_rows)} —— 先查再审计")
    keys = sorted(set(old_rows) & set(new_rows))
    only_old = set(old_rows) - set(new_rows)
    only_new = set(new_rows) - set(old_rows)
    if only_old or only_new:
        print(f"⚠️ 键集不一致：仅旧 {sorted(only_old)[:5]}… 仅新 {sorted(only_new)[:5]}…")

    # ---- 分类 ----
    flips = []
    tag_changed = 0
    for k in keys:
        o, n = old_rows[k], new_rows[k]
        pair_o = (o["state"], o["score"])
        pair_n = (n["state"], n["score"])
        tag_flip = o["tag_id"] != n["tag_id"]
        if pair_o == pair_n:
            if tag_flip:
                tag_changed += 1
                flips.append({
                    "类别": "挂靠变化", "组": k[0], "req": k[1],
                    "text": o["text"], "旧": f"{pair_o[0]}/{pair_o[1]}@{o['tag_id']}",
                    "新": f"{pair_n[0]}/{pair_n[1]}@{n['tag_id']}",
                })
            continue
        ro, rn = _rank(*pair_o), _rank(*pair_n)
        if ro < 0 or rn < 0:
            cat = "其他（未知状态）"
        elif rn > ro:
            cat = "upgrade"
        else:
            cat = "downgrade"
        flips.append({
            "类别": cat, "组": k[0], "req": k[1], "text": o["text"],
            "旧": f"{pair_o[0]}/{pair_o[1]}@{o['tag_id']}",
            "新": f"{pair_n[0]}/{pair_n[1]}@{n['tag_id']}",
        })

    from collections import Counter
    cnt = Counter(f["类别"] for f in flips)
    print(f"翻转总数 {len(flips)}（挂靠标签单变 {tag_changed}）")
    for c, m in cnt.most_common():
        print(f"  {c}: {m}")

    # ---- 深查：翻转涉及的组重放（零模型）----
    manifest = _load(Path(args.manifest))
    manifest_dir = Path(args.manifest).resolve().parent
    by_name = {item["name"]: item for item in manifest["inputs"]}
    groups = sorted({f["组"] for f in flips})
    db = SessionLocal()
    try:
        index = load_index(db, with_vectors=False)
    finally:
        db.close()

    deep: Dict[str, Dict[str, Any]] = {}
    replay_bad = 0
    # ⚠️ 与探针同款：纯计算路径 ⇒ 零模型调用（不设这个 run_analysis 会走模型）
    settings.PER_ITEM_MODEL_JUDGING = False
    for gi, g in enumerate(groups, 1):
        item = by_name.get(g)
        if item is None:
            print(f"⚠️ 组 {g} 不在 manifest 里，跳过重放")
            continue
        jd_text = Path(_resolve(manifest_dir, item["jd"])).read_text(encoding="utf-8")
        cv_text = Path(_resolve(manifest_dir, item["resume"])).read_text(encoding="utf-8")
        resume_path = _resolve(manifest_dir, item["resume"])

        reqs0, _evs0, res0 = _replay_group(jd_text, cv_text, index, False)
        off_pairs = {j.req_code: (j.state, j.score) for j in res0.judgements}
        old_pairs = {rc: (r["state"], r["score"])
                     for (gg, rc), r in old_rows.items() if gg == g}
        off_diff = [rc for rc in old_pairs
                    if rc in off_pairs and off_pairs[rc] != old_pairs[rc]]
        if off_diff:
            replay_bad += 1
            print(f"⚠️ [{g}] 开关关重放 vs 旧产物偏差 {len(off_diff)} 条: {off_diff[:8]}")

        reqs1, evs1, res1 = _replay_group(jd_text, cv_text, index, True)
        on_pairs = {j.req_code: (j.state, j.score) for j in res1.judgements}
        new_pairs = {rc: (r["state"], r["score"])
                     for (gg, rc), r in new_rows.items() if gg == g}
        on_diff = [rc for rc in new_pairs
                   if rc in on_pairs and on_pairs[rc] != new_pairs[rc]]
        if on_diff:
            replay_bad += 1
            print(f"⚠️ [{g}] 开关开重放 vs 新产物偏差 {len(on_diff)} 条: {on_diff[:8]}")

        jmap = {j.req_code: j for j in res1.judgements}
        rmap = {r.req_code: r for r in reqs1}
        for f in flips:
            if f["组"] != g:
                continue
            rc = f["req"]
            j = jmap.get(rc)
            row: Dict[str, Any] = dict(f)
            row["重放偏差"] = bool(
                (rc in off_diff) or (rc in on_diff))
            if j is not None:
                yv = (j.search_trace or {}).get("year_verify")
                row["year_verify"] = yv
                row["新reason"] = j.reason
                row["新missing"] = j.missing
                row["新cited_ev"] = j.cited_ev
                req_obj = rmap.get(rc)
                n = parse_min_years(req_obj.text or "") if req_obj is not None else None
                row["n_抽取"] = n
                if req_obj is not None:
                    # 波 2 Task 4.5 起通道吃**简历级**工作块，R 由 matcher 直测
                    # —— 审计清单随之改为简历级（不再取候选集）。
                    row["工作经历块"] = [
                        {
                            "ev_code": ev.ev_code,
                            "起止": [((ev.time_range or {}).get("start_year")),
                                    ((ev.time_range or {}).get("end_year"))],
                            "role": ev.role,
                            "命中信号数": len(matcher_hit_signals(req_obj, ev)),
                            "原文": (ev.raw_quote or "")[:160],
                        }
                        for ev in evs1
                        if (getattr(ev, "source", "") or "") == "工作经历"
                    ]
            row["简历文件"] = resume_path
            deep[f"{g}|{rc}"] = row
        print(f"[{gi}/{len(groups)}] {g} 重放完（关偏差 {len(off_diff)} / 开偏差 {len(on_diff)}）",
              flush=True)

    out = {
        "old_dir": str(old_dir), "new_dir": str(new_dir),
        "翻转总数": len(flips),
        "分类": dict(cnt),
        "挂靠标签单变": tag_changed,
        "重放偏差组数": replay_bad,
        "flips": flips,
        "深查": deep,
    }
    Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1),
                              encoding="utf-8")
    print(f"\ndump -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
