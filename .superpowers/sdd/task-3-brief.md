### Task 3: 毒标签 × 信号草案生成脚本

**Files:**
- Create: `backend/exp/build_signal_overrides.py`
- 输出（运行产物，随批提交）: `backend/exp/packs/信号重写草案_波1.json`、`backend/exp/packs/信号重写草案_波1.md`

**Interfaces:**
- Consumes: `%TEMP%/aijm_caliber/aijm_caliber_reqs.json`（探针产物：每条要求的挂靠标签与信号）、`%TEMP%/aijm_caliber/aijm_caliber_unproven.json`（未证明明细）；`model_input_cache`（DB 在线）取简历证据原文。
- Produces: 草案 JSON：`{"tags": [{"tag_id","tag_name","current_signals","mis_aligned_reqs":[…],"evidence_quotes":[…],"candidates":[…]}], "ranked": ["tag_name", …]}`（按毒度降序）；Task 4–6 按榜切片取标签。

- [ ] **Step 1: 写脚本**（完整代码）

```python
"""毒标签 × 信号草案生成（波 1 内容侧的工作清单）✓ ✓

对每个「毒标签」（挂在它上面的要求里判「简历未证明」最多的）：
1. 收集挂在该标签上的要求文本 + 这些要求所属组的简历证据原文；
2. 候选信号 = 在「≥2 条要求文本」且「≥1 条证据原文」里都出现的原子词
   （CJK 2-gram + ASCII 词），剔除现状信号与泛用词黑名单；
3. 产草案 JSON + md（供起草人圈定每标签 5–10 条终稿）。

用法：PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/build_signal_overrides.py
⚠️ 零模型调用（探针产物 + 缓存）。
"""
from __future__ import annotations
import json, os, re, sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HERE = Path(__file__).parent
TMP = Path(os.path.expandvars(r"%TEMP%")) / "aijm_caliber"
GENERIC = set("结果 流程 沟通 协作 产品 项目 管理 负责 参与 推进 能力 经验 相关 良好 具备 熟悉 精通 了解 掌握 使用 开展 制定 组织 优化 提升 建设".split())


def _tokens(text: str) -> Counter:
    latin = re.findall(r"[A-Za-z][A-Za-z0-9+#.]{1,}", text)
    cjk = re.findall(r"[\u4e00-\u9fff]{2,}", text)
    grams: Counter = Counter(t.lower() for t in latin)
    for seg in cjk:
        for i in range(len(seg) - 1):
            g = seg[i:i + 2]
            if g not in GENERIC:
                grams[g] += 1
    return grams


def main() -> int:
    from app.db.database import SessionLocal
    from app.services.input_cache import load_resume_evidences
    from app.services.structuring import resume_hash

    reqs = json.loads((TMP / "aijm_caliber_reqs.json").read_text(encoding="utf-8"))
    # 每条：{"组","req_code","text","挂靠标签id","挂靠标签名","挂靠方式","score",...}
    by_tag: Dict[str, Dict] = defaultdict(lambda: {"reqs": [], "组": set()})
    for r in reqs:
        tid, tname = r.get("挂靠标签id"), r.get("挂靠标签名")
        if not tid:
            continue
        e = by_tag[tid]
        e["name"] = tname
        e["reqs"].append(r)
        e["组"].add(r.get("组"))

    # 组 → 简历证据原文（缓存）
    man = json.loads((HERE / "samples" / "manifest_anchor50.json").read_text(encoding="utf-8"))
    dir_ = (HERE / "samples").resolve()
    db = SessionLocal()
    try:
        group_ev = {}
        for it in man["inputs"]:
            rh = resume_hash((dir_ / it["resume"]).read_text(encoding="utf-8"))
            evs = load_resume_evidences(db, rh)
            group_ev[it["name"]] = [b.raw_quote for b in evs]
    finally:
        db.close()

    tags = []
    for tid, e in by_tag.items():
        req_texts = [r["text"] for r in e["reqs"]]
        unproven = [r for r in e["reqs"] if r.get("score") is None]
        if len(unproven) < 3:                      # 毒度门槛：≥3 条未证明才入榜
            continue
        ev_texts = [q for g in e["组"] for q in group_ev.get(g, [])]
        rq = Counter()
        for t in req_texts:
            rq += _tokens(t)
        ev = Counter()
        for t in ev_texts:
            ev += _tokens(t)
        cur = set()
        for r in e["reqs"]:
            for s in (r.get("标签信号") or []):
                cur.add(str(s).lower())
        cands = [w for w, c in rq.most_common(60)
                 if c >= 2 and ev[w] > 0 and w.lower() not in cur and w not in GENERIC
                 and len(w) >= 2][:12]
        tags.append({"tag_id": tid, "tag_name": e["name"],
                     "poison": len(unproven), "aligned": len(e["reqs"]),
                     "current_signals": sorted(cur),
                     "mis_aligned_reqs": [r["text"] for r in unproven[:8]],
                     "evidence_quotes": ev_texts[:6],
                     "candidates": cands})
    tags.sort(key=lambda x: -x["poison"])
    out = {"基线说明": "探针产物（2026-12-12，B1 开）派生的毒标签榜；candidates 供起草人圈定，不自动生效",
           "tags": tags, "ranked": [t["tag_name"] for t in tags]}
    (HERE / "packs" / "信号重写草案_波1.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    lines = ["# 波 1 信号重写草案（按毒度降序）", "",
             "| # | 标签 | 毒度 | 现信号 | 候选（圈 5–10 条） |", "|---|---|---|---|---|"]
    for i, t in enumerate(tags, 1):
        lines.append(f"| {i} | {t['tag_id']} {t['tag_name']} | {t['poison']}/{t['aligned']} | "
                     f"{'、'.join(list(t['current_signals'])[:6])} | {'、'.join(t['candidates'])} |")
    (HERE / "packs" / "信号重写草案_波1.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"入榜标签 {len(tags)} 个；前 8: {[t['tag_name'] for t in tags[:8]]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

⚠️ 草案 JSON 里的字段名（`挂靠标签id` 等）以 `aijm_caliber_reqs.json` 实际结构为准——Step 2 先 `PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -c "import json,os;d=json.load(open(os.path.expandvars(r'%TEMP%/aijm_caliber/aijm_caliber_reqs.json'),encoding='utf-8'));print(json.dumps(d[0],ensure_ascii=False)[:400])"` 核对字段名，对不上就改脚本里的取值键（只改键名，不改逻辑）。

- [ ] **Step 2: 核对字段名 → Step 3: 跑脚本**

Run: `PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/build_signal_overrides.py`
Expected: `入榜标签 ≥ 20 个`，且前几名包含 U2 实锤标签（Python后端开发 / 绩效管理 / OA办公自动化 / 招聘管理）。

- [ ] **Step 4: Commit**

```bash
git add backend/exp/build_signal_overrides.py backend/exp/packs/信号重写草案_波1.json backend/exp/packs/信号重写草案_波1.md
git diff --cached --name-only | grep -iE "\.env$|\.key|\.pem|shots/|\.png$"
git commit -m "feat(词表): 毒标签信号草案生成脚本 + 波1工作清单（波1 Task3）"
```

---

