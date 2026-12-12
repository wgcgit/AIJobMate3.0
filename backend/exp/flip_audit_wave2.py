"""波 2 Task 6 翻转审计 —— 规则侧三小项（排序/名称核心词/同义词）vs 上一状态。

## 与 Task 4 版的差别

Task 6 的翻转全部由**对齐层**驱动（检索排序键 / 名称核心词 / 同义词表），
不需要重放判定链：状态/分数/锚定在两份探针产物的 reqs JSON 里都有，
判「真杀假 / 真证假杀」的全部材料 = **每条证据原文 × 旧/新锚标签的信号集**
（`contains_signal` 机械命中 + 人工读原文）。

⇒ 本脚本：对照两份产物 → 分类 upgrade / downgrade / 挂靠变化 →
  对每条翻转补齐「旧锚信号 / 新锚信号 对每条证据的机械命中」清单，
  含 ev_code、证据原文摘录（供逐条对照简历）。
  **零模型、零判定重放、只读**；产物落 `--out`（探针纪律：不进仓库）。

## 用法

```bash
cd backend
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/flip_audit_wave2.py \
    --old /d/tmp/aijm_caliber_b6a_backup --out /d/tmp/wave2_flip_t6a.json
```

`--new` 缺省 = `%TEMP%/aijm_caliber`（真探针的权威产物）。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.db.database import SessionLocal  # noqa: E402
from app.services.analysis import resume_hash  # noqa: E402
from app.services.input_cache import load_resume_evidences  # noqa: E402
from app.services.vocabulary import normalize_for_match, signal_matches  # noqa: E402
from app.services.vocabulary_loader import load_index  # noqa: E402

#: 档位序 —— 只用于分类 upgrade/downgrade，不参与任何判定。
_RANK: Dict[str, Dict[Any, float]] = {
    "满足": {5: 5.0, 4: 4.0, 3: 3.0},
    "部分满足": {2: 2.0, 1: 1.0},
    "简历未证明": {None: 0.0},
}


def _rank(state: str, score) -> float:
    tab = _RANK.get(state)
    if tab is None:
        return -1.0
    return tab.get(score, 2.5)


def _load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _key_rows(reqs: List[Dict[str, Any]]):
    return {(r["组"], r["req_code"]): r for r in reqs}


def _signals_of(index, tag_id) -> List[str]:
    """对齐层回填给要求的**全量信号集**（signals + 标准名 + 同义词）。

    与 `alignment._signals_of` 同构 —— 判定层就按这个集合数命中。
    """
    entry = index.by_id.get(tag_id)
    if entry is None:
        return []
    out: List[str] = []
    for s in list(entry.required_signals) + [entry.name] + list(entry.synonyms):
        if s and s not in out:
            out.append(s)
    return out


def _hits(evidence: str, signals: List[str]) -> List[str]:
    """与判定层 `hit_signals(evidence_haystack(ev), signals)` 同口径。

    `signal_matches` 含词项级匹配（信号 ⊃ 查询词项也算命中），
    只做整串 contains 会漏掉「证据含『可视化』、信号是『可视化分析』」这类命中。
    """
    hay = normalize_for_match(evidence or "")
    if not hay:
        return []
    return [s for s in signals if s and signal_matches(hay, normalize_for_match(s))]


def main() -> int:
    ap = argparse.ArgumentParser(description="波2 Task6 规则侧翻转审计（零模型只读）")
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
                    "text": o["text"],
                    "旧": f"{pair_o[0]}/{pair_o[1]}@{o['tag_id']}",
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

    # ---- 深查：证据 × 新旧锚信号（零模型、零重放）----
    db = SessionLocal()
    try:
        index = load_index(db, with_vectors=False)
    finally:
        db.close()

    # 证据块按组定位：组名 ↔ manifest 条目一一对应，
    # evidences 由 input_cache 按 resume 文本 hash 取（与探针同一份缓存）。
    manifest_path = Path(os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        "samples", "manifest_anchor50.json"))
    manifest = _load(manifest_path)
    mdir = manifest_path.parent
    by_name = {item["name"]: item for item in manifest["inputs"]}

    def _resolve(p: str) -> str:
        pp = Path(p)
        return str(pp) if pp.is_absolute() else str((mdir / pp).resolve())

    deep: Dict[str, Dict[str, Any]] = {}
    ev_cache: Dict[str, List[Dict[str, Any]]] = {}
    for f in flips:
        g, rc = f["组"], f["req"]
        item = by_name.get(g)
        row = dict(f)
        o = old_rows[(g, rc)]
        n = new_rows[(g, rc)]
        old_sigs = _signals_of(index, o.get("tag_id"))
        new_sigs = _signals_of(index, n.get("tag_id"))
        row["旧锚"] = {
            "tag_id": o.get("tag_id"), "tag_name": o.get("tag_name"),
            "方式": o.get("挂靠方式"), "依据": o.get("挂靠依据"),
            "signals": old_sigs,
        }
        row["新锚"] = {
            "tag_id": n.get("tag_id"), "tag_name": n.get("tag_name"),
            "方式": n.get("挂靠方式"), "依据": n.get("挂靠依据"),
            "signals": new_sigs,
        }
        # 证据块：走与探针同款的 input_cache
        if item is None:
            row["证据"] = []
            row["备注"] = "组不在 manifest 里，证据没法定位"
        else:
            cache_key = (g, "resume")
            if cache_key not in ev_cache:
                cv_text = Path(_resolve(item["resume"])).read_text(encoding="utf-8")
                s = SessionLocal()
                try:
                    evs = load_resume_evidences(s, resume_hash(cv_text))
                finally:
                    s.close()
                ev_cache[cache_key] = [
                    {
                        "ev_code": ev.ev_code,
                        "source": getattr(ev, "source", "") or "",
                        # 与判定层 `evidence_haystack` 同一口径：原文+动作+技术
                        "原文": " ".join(filter(None, [
                            getattr(ev, "raw_quote", "") or "",
                            getattr(ev, "action", "") or "",
                            getattr(ev, "tech", "") or "",
                        ]))[:200],
                    }
                    for ev in evs
                ]
            ev_rows = []
            for ev in ev_cache[cache_key]:
                ho = _hits(ev["原文"], old_sigs)
                hn = _hits(ev["原文"], new_sigs)
                if ho or hn:
                    ev_rows.append({**ev, "旧锚命中": ho, "新锚命中": hn})
            row["证据（新旧锚有命中的）"] = ev_rows
            row["证据命中数"] = {
                "旧锚有命中的证据块": len({e["ev_code"] for e in ev_rows if e["旧锚命中"]}),
                "新锚有命中的证据块": len({e["ev_code"] for e in ev_rows if e["新锚命中"]}),
            }
        deep[f"{g}|{rc}"] = row

    out = {
        "old_dir": str(old_dir), "new_dir": str(new_dir),
        "翻转总数": len(flips),
        "分类": dict(cnt),
        "挂靠标签单变": tag_changed,
        "flips": flips,
        "深查": deep,
    }
    Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1),
                              encoding="utf-8")
    print(f"\ndump -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
