"""立项卡 β 离线实验 —— 族先验 / 族内优先检索：**前提是否成立** + 变体穷举

## 背景（立项卡 β，`docs/V3.2-拍板执行-20261213.md` §二）

假设：把「**需求侧的族**」当成检索先验（族内候选优先 / 异族降权），
能不能消掉**跨族毒标签**（如「学历要求 → 教育行业经验 #1247」）、
能不能让 R20「跨端开发经验」**回满**。

## 本脚本回答三件事（全离线、零模型调用、只读 MySQL）

### 1. `census` —— 前提检查 + 变体穷举（逐条重放生产同款检索）

对锚定集 50 组的每一条要求，用**生产同款** `VocabularyIndex.search`
（`retrieval_query` 取查询串 → `search(query, family=…, top_k=8)`）
逐条重放，对每个变体臂产出：

| 指标 | 含义 |
|---|---|
| 逐位一致条数 | 与 post3 基线（现制产物）**tag_id 完全相同**的要求条数 |
| 翻转条数 | tag_id 变了的要求条数（= 下游判定输入变了 ⇒ 分数会动） |
| 跨族毒挂数 | 挂到的标签**族 ≠ 需求侧族**的条数（毒挂的直接口径） |
| #1247 挂靠数 | 挂到「教育行业经验 #1247」的条数（α 里那 50 条学历毒挂的标签） |
| 学历行挂靠数 | 学历类要求里**挂上了词表**的条数（post3 里这批全挂不上） |
| α 坏点数 | α 普查口径的坏点（并列在 1.000 且胜出锚对查询零信号命中、并列对手有命中） |
| R20 行 | R20 的状态/分数/挂靠标签 |

**六个臂**：

| 臂 | 旗 | 需求侧族 | 说明 |
|---|---|---|---|
| `base` | — | 无（None） | 现制复现（与 post3 对照 ⇒ 脚本自检） |
| `none` | 无 | 无（None） | 现制（无旗） |
| `same_family_first` | 同族优先 | 无（None） | **变体开着、但需求侧无族** ⇒ 应当逐位空转 |
| `prior_1.5` | 族先验 ×1.5 | 无（None） | 同上 |
| `cf_base` | 无 | **注入**（JD 侧族） | 反事实基线：**补法落地后**的现制（族粗筛生效） |
| `cf_same_family_first` | 同族优先 | **注入** | 补法 + 同族优先 |
| `cf_prior_1.5` | 族先验 ×1.5 | **注入** | 补法 + 族先验 |

「注入」= 把 **JD 侧岗位族**（`exp/samples/manifest_anchor50.json` 的 `family`
字段 ⇒ 经 `_JD_FAMILY_TO_TAG_FAMILY` 映射到词表族）当成**需求侧族**喂进
`search(family=…)` —— 这正是「补法落地后 `r.family_id` 有值」的等价模拟。

### 2. `table` —— 变体全表（从探针产物读四数 / B 类 / R20）

读每个变体的探针产物（`caliber_probe.py --out-dir <目录>`），
对照基线目录，逐变体给四数、B 类、R20 三查、翻转审计
（口径与 `exp/align_alpha_experiment.py table` 同款，可直接对照）。

### 3. `flip` —— 真杀审计（锚级，机械口径）

对**锚发生翻转**的要求，用简历证据原文机械命中旧锚/新锚的信号集，
分类：`假证明拆除` / `真杀嫌疑` / `真证候选` / `假证明嫌疑` / `仅锚移`。

## 用法

```bash
cd backend
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/align_beta_experiment.py census \\
  --base-reqs /d/tmp/aijm_caliber_zhilil_backup/post3/aijm_caliber_reqs.json \\
  --out /d/tmp/aijm_beta/census.json
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/align_beta_experiment.py table \\
  --base /d/tmp/aijm_caliber_zhilil_backup/post3 \\
  --variant same_family_first=/d/tmp/aijm_beta/arm_sff \\
  --out /d/tmp/aijm_beta/table.json
```

⚠️ **产物不许写进 `%TEMP%/aijm_caliber`**（那是现制的产物目录）✓ ✓。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, HERE)

from anchor_metrics import (  # noqa: E402
    BAND_LEVEL,
    load_labels,
    spearman,
)
from scale_recal_experiment import (  # noqa: E402
    FROZEN_PRD_LINES,
    agreement_at,
    ceiling_fast,
    rho_of,
)

from app.db.database import SessionLocal  # noqa: E402
from app.services.analysis import resume_hash  # noqa: E402
from app.services.input_cache import load_jd_requirements, load_resume_evidences  # noqa: E402
from app.services.structuring import jd_hash  # noqa: E402
from app.services.vocabulary import (  # noqa: E402
    covered_ratio,
    normalize_for_match,
    query_terms,
    retrieval_query,
    signal_matches,
)
from app.services.vocabulary_loader import load_index  # noqa: E402

#: B 类 8 条（与 `exp/recheck_b_class.py` / α 实验同一份清单）
B_ITEMS = [
    ("后端开发_02_same_10_java_backend2", "R02"),
    ("电商后端_01_same_06_java_ecom", "R24"),
    ("数据分析_02_same_07_data2", "R09"),
    ("软件测试_01_same_09_qa", "R07"),
    ("UI-UX设计_01_same_12_uiux", "R01"),
    ("UI-UX设计_01_same_12_uiux", "R16"),
    ("人力资源_01_same_16_hr", "R07"),
    ("后端开发_01_same_02_java_strong", "R05"),
]

#: 学历类要求的判据（与 `caliber_probe.py` 同款）
_EDU_KEYWORDS = ("学历", "本科", "硕士", "博士", "大专", "研究生", "学士")

#: α 坏点口径的锚标签：毒标签「教育行业经验」= #1247
_TAG_EDU_INDUSTRY = 1247

#: JD 侧岗位族 ⇒ 词表族（**补法落地的映射表**；JD 侧族名与词表族名不是一套）
#:
#: ⚠️ JD 侧的 10 个族名里，只有 6 个与词表族同名；其余 4 个必须映射
#: （电商后端 → 后端开发 / 用户运营 → 运营 / 市场营销 → 市场营销），
#: 否则「族」这一层在检索侧根本对不上 ⇒ 先验无从谈起。
_JD_FAMILY_TO_TAG_FAMILY: Dict[str, str] = {
    "后端开发": "后端开发",
    "电商后端": "后端开发",
    "数据分析": "数据分析",
    "前端开发": "前端开发",
    "软件测试": "软件测试",
    "UI/UX设计": "UI/UX设计",
    "产品经理": "产品经理",
    "用户运营": "运营",
    "市场营销": "市场营销",
    "人力资源": "人力资源",
}

#: R20 盯的那组（与 α 实验同款）
_R20_GROUP = "前端开发_02_same_05_frontend"


def _read_json(path: str):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _is_edu(text: str) -> bool:
    return any(k in (text or "") for k in _EDU_KEYWORDS)


# ---------------------------------------------------------------- census


def _load_pre_requirements(manifest_path: str) -> Dict[Tuple[str, str], Any]:
    """从缓存取**对齐前**的要求集（零模型调用 ⇒ 只读 MySQL）。"""
    manifest = _read_json(manifest_path)
    manifest_dir = Path(manifest_path).resolve().parent
    out: Dict[Tuple[str, str], Any] = {}
    for item in manifest["inputs"]:
        name = item["name"]
        jd_text = (manifest_dir / item["jd"]).resolve().read_text(encoding="utf-8")
        s = SessionLocal()
        try:
            reqs = load_jd_requirements(s, jd_hash(jd_text))
        finally:
            s.close()
        for r in (reqs or []):
            out[(name, r.req_code)] = r
    return out


def _group_family(manifest_path: str) -> Dict[str, str]:
    """组名 → JD 侧岗位族（manifest 的 `family` 字段）。"""
    manifest = _read_json(manifest_path)
    return {item["name"]: item.get("family") or "" for item in manifest["inputs"]}


def _arms() -> List[Dict[str, Any]]:
    """七个臂：三个「无需求侧族」+ 三个「注入需求侧族」（反事实）+ 一个自检。"""
    return [
        {"名": "base", "旗": None, "注入": False},
        {"名": "none", "旗": None, "注入": False},
        {"名": "same_family_first", "旗": "same_family_first", "注入": False},
        {"名": "prior_1.5", "旗": "prior_1.5", "注入": False},
        {"名": "cf_base", "旗": None, "注入": True},
        {"名": "cf_same_family_first", "旗": "same_family_first", "注入": True},
        {"名": "cf_prior_1.5", "旗": "prior_1.5", "注入": True},
    ]


def _census_chunk(plans: List[Dict[str, Any]]) -> Dict[str, Any]:
    """一个进程里跑完一批计划（七个臂各一遍）⇒ 返回可求和的计数。"""
    from app.core.config import settings
    from app.services.vocabulary import resolve_family_variant

    db = SessionLocal()
    try:
        index = load_index(db)
    finally:
        db.close()

    out: Dict[str, Any] = {}
    for arm in _arms():
        flag = arm["旗"]
        if flag:
            resolve_family_variant(flag)          # 未知旗名 ⇒ 这里就抛错
        settings.ALIGN_FAMILY_VARIANT = flag      # None = 现制逐位不变
        inject = arm["注入"]

        n_same = n_flip = n_cross = n_1247 = n_edu_hang = 0
        n_bad = 0
        r20_rows: List[Dict[str, Any]] = []
        flips: List[Dict[str, Any]] = []
        for p in plans:
            family = p["需求侧族(注入)"] if inject else None
            cands, _trace = index.search(p["query"], family=family, top_k=8)
            best = cands[0] if cands and cands[0].score > 0 else None
            tag_id = best.tag_id if best else None
            if tag_id == p["基线tag_id"]:
                n_same += 1
            else:
                n_flip += 1
                flips.append({
                    "组": p["组"], "req_code": p["req_code"],
                    "基线": p["基线tag_id"], "变体": tag_id,
                    "text": p["text"][:50],
                })
            if best is not None:
                if inject and best.family_id != family:
                    n_cross += 1
                if tag_id == _TAG_EDU_INDUSTRY:
                    n_1247 += 1
                if _is_edu(p["text"]):
                    n_edu_hang += 1
            # α 坏点口径：并列在 1.000 且胜出锚对查询零信号命中、并列对手有命中
            if cands and cands[0].score > 0:
                nq = normalize_for_match(p["query"])
                terms = query_terms(nq)
                top_score = cands[0].score
                tie = [c for c in top_score_tie(cands, top_score)]
                if len(tie) > 1 and top_score >= 1.0:
                    win_hits = _sig_hits(index, tie[0].tag_id, nq, terms)
                    if win_hits == 0:
                        for c in tie[1:]:
                            if _sig_hits(index, c.tag_id, nq, terms) >= 1:
                                n_bad += 1
                                break
            if p["req_code"] == "R20":
                r20_rows.append({
                    "组": p["组"],
                    "state": p["基线state"], "score": p["基线score"],
                    "基线tag": p["基线tag_id"],
                    "变体tag": tag_id,
                    "变体tag名": best.tag_name if best else None,
                    "变体族": best.family_id if best else None,
                })

        out[arm["名"]] = {
            "一致": n_same, "翻转": n_flip, "跨族": n_cross,
            "1247": n_1247, "edu": n_edu_hang, "坏点": n_bad,
            "R20": r20_rows, "flips": flips,
        }
    settings.ALIGN_FAMILY_VARIANT = None           # 收工还原
    return out


def top_score_tie(cands, top_score):
    """顶分并列的候选（与 α 实验同款口径）。"""
    return [c for c in cands if c.score == top_score]


def run_census(base_reqs_path: str, manifest_path: str, out_path: str) -> int:
    """前提检查 + 变体穷举（逐条重放生产同款检索）。

    ⚠️ **并行**：全表检索每条 ~0.64s ⇒ 1215 条 × 7 臂串行 ≈ 90 分钟
    ⇒ 按 CPU 数切块（`multiprocessing.Pool`）⇒ 每个进程自己载入索引。
    """
    import multiprocessing as mp

    base_rows = _read_json(base_reqs_path)
    pre = _load_pre_requirements(manifest_path)
    fam_of_group = _group_family(manifest_path)

    # ---- 逐条计划：查询串 + 需求侧族（注入用）----
    plans: List[Dict[str, Any]] = []
    for row in base_rows:
        key = (row["组"], row["req_code"])
        r = pre.get(key)
        if r is None:
            continue
        query = retrieval_query(r.capability, r.text)
        if not query.strip():
            continue
        jd_family = fam_of_group.get(row["组"]) or ""
        plans.append({
            "组": row["组"],
            "req_code": row["req_code"],
            "query": query,
            "text": row.get("text") or "",
            "基线tag_id": row.get("tag_id"),
            "基线挂上": bool(row.get("挂上词表")),
            "基线state": row.get("state"),
            "基线score": row.get("score"),
            "需求侧族(注入)": _JD_FAMILY_TO_TAG_FAMILY.get(jd_family, jd_family) or None,
        })

    n_cpu = max(1, min(6, (os.cpu_count() or 2)))
    chunk = max(1, len(plans) // (n_cpu * 4))
    chunks = [plans[i:i + chunk] for i in range(0, len(plans), chunk)]
    print(f"计划 {len(plans)} 条 ⇒ 切 {len(chunks)} 块 × {n_cpu} 进程并行", flush=True)

    if n_cpu > 1 and len(chunks) > 1:
        with mp.get_context("spawn").Pool(n_cpu) as pool:
            parts = pool.map(_census_chunk, chunks)
    else:
        parts = [_census_chunk(c) for c in chunks]

    results: Dict[str, Any] = {}
    for arm in _arms():
        name = arm["名"]
        agg = {
            "旗": arm["旗"],
            "注入需求侧族": arm["注入"],
            "逐位一致": sum(p[name]["一致"] for p in parts),
            "翻转": sum(p[name]["翻转"] for p in parts),
            "跨族毒挂": sum(p[name]["跨族"] for p in parts),
            "#1247挂靠": sum(p[name]["1247"] for p in parts),
            "学历行挂靠": sum(p[name]["edu"] for p in parts),
            "α坏点": sum(p[name]["坏点"] for p in parts),
            "R20": [r for p in parts for r in p[name]["R20"]],
            "_flips": [f for p in parts for f in p[name]["flips"]][:400],
        }
        results[name] = agg
        print(f"[{name:<22}] 一致 {agg['逐位一致']}/{len(plans)}  翻转 {agg['翻转']}  "
              f"跨族毒挂 {agg['跨族毒挂']}  #1247 {agg['#1247挂靠']}  "
              f"学历挂靠 {agg['学历行挂靠']}  α坏点 {agg['α坏点']}", flush=True)

    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    Path(out_path).write_text(
        json.dumps({"总条数": len(plans), "臂": results}, ensure_ascii=False,
                   indent=1, default=str),
        encoding="utf-8")
    print(f"\ncensus 已写入 {out_path}")
    return 0


def _sig_hits(index, tag_id: int, nq: str, terms) -> int:
    """该标签的 `required_signals` 对查询串的命中条数。"""
    entry = index.by_id.get(tag_id)
    if entry is None:
        return 0
    return sum(1 for sg in entry.norm_signals
               if sg and signal_matches(nq, sg, terms))


# ---------------------------------------------------------------- table


def _four_numbers(probe_path: str, reqs_path: str,
                  labels, labels_r2) -> Dict[str, Any]:
    reqs = _read_json(reqs_path)
    probe = _read_json(probe_path)
    n_unproven = sum(1 for r in reqs if r.get("state") == "简历未证明")
    n_unaligned = sum(1 for r in reqs if not r.get("挂上词表"))

    mx: List[Tuple[str, float, int]] = []
    mx_r2: List[Tuple[str, float, int]] = []
    ext: List[Tuple[str, float, int]] = []
    ext_r2: List[Tuple[str, float, int]] = []
    for row in probe["rows"]:
        name, raw, fl = row["name"], row.get("现状矩阵分"), row.get("现状分数")
        if raw is None:
            continue
        lab, lab2 = labels.get(name), (labels_r2 or {}).get(name)
        if lab is None:
            continue
        lvl = BAND_LEVEL[lab["band"]]
        lvl2 = BAND_LEVEL[lab2["band"]] if lab2 else None
        mx.append((name, raw, lvl))
        mx_r2.append((name, raw, lvl2))
        if fl is not None:
            ext.append((name, fl, lvl))
            ext_r2.append((name, fl, lvl2))
    frozen_mx = agreement_at(mx, FROZEN_PRD_LINES)
    frozen_mx_r2 = agreement_at(mx_r2, FROZEN_PRD_LINES)
    frozen_ext = agreement_at(ext, FROZEN_PRD_LINES)
    frozen_ext_r2 = agreement_at(ext_r2, FROZEN_PRD_LINES)
    ceil_v, _thr = ceiling_fast(mx)
    rho = rho_of(mx)
    return {
        "未证明": n_unproven,
        "挂不上": n_unaligned,
        "出分组": len(ext),
        "对外@PRD线_vs_r2": f"{frozen_ext_r2['hit']}/{frozen_ext_r2['n']}"
                            f"={frozen_ext_r2['rate']:.3f}",
        "对外_vs合并": f"{frozen_ext['hit']}/{frozen_ext['n']}"
                       f"={frozen_ext['rate']:.3f}",
        "矩阵@PRD线_vs_r2": f"{frozen_mx_r2['hit']}/{frozen_mx_r2['n']}"
                            f"={frozen_mx_r2['rate']:.3f}",
        "矩阵_vs合并": f"{frozen_mx['hit']}/{frozen_mx['n']}"
                       f"={frozen_mx['rate']:.3f}",
        "ρ_vs合并": round(rho, 3) if rho is not None else None,
        "可达上限_vs合并": round(ceil_v, 3),
    }


def _b_class(reqs: List[Dict[str, Any]]) -> Tuple[int, List[str]]:
    by_key = {(r["组"], r["req_code"]): r for r in reqs}
    flipped, missing = 0, []
    for key in B_ITEMS:
        r = by_key.get(key)
        if r is None:
            missing.append(str(key))
            continue
        if r.get("state") != "简历未证明":
            flipped += 1
    return flipped, missing


def _r20_rows(reqs: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    out = []
    for r in reqs:
        if r.get("req_code") != "R20":
            continue
        out.append({
            "组": r["组"], "state": r.get("state"), "score": r.get("score"),
            "tag": f"{r.get('tag_name')}#{r.get('tag_id')}",
            "挂靠方式": r.get("挂靠方式"),
        })
    return out


def _load_group_evidences(manifest_path: str) -> Dict[str, List[str]]:
    """每组简历证据原文列表（机械命中审计用；缓存 ⇒ 零模型）。"""
    manifest = _read_json(manifest_path)
    manifest_dir = Path(manifest_path).resolve().parent
    out: Dict[str, List[str]] = {}
    for item in manifest["inputs"]:
        name = item["name"]
        cv_text = (manifest_dir / item["resume"]).resolve().read_text(encoding="utf-8")
        s = SessionLocal()
        try:
            evs = load_resume_evidences(s, resume_hash(cv_text))
        finally:
            s.close()
        quotes = []
        for ev in evs:
            hay = " ".join(filter(None, [
                getattr(ev, "raw_quote", "") or "",
                getattr(ev, "action", "") or "",
                getattr(ev, "tech", "") or "",
            ]))
            if hay:
                quotes.append(hay)
        out[name] = quotes
    return out


def _all_signals(index, tag_id) -> List[str]:
    if not tag_id:
        return []
    entry = index.by_id.get(tag_id)
    if entry is None:
        return []
    out: List[str] = []
    for s in list(entry.required_signals) + [entry.name] + list(entry.synonyms):
        if s and s not in out:
            out.append(s)
    return out


def _signal_hits_against(quotes: List[str], signals: List[str]) -> int:
    n = 0
    for q in quotes:
        hay = normalize_for_match(q or "")
        if not hay:
            continue
        if any(s and signal_matches(hay, normalize_for_match(s)) for s in signals):
            n += 1
    return n


def run_table(base_dir: str, variant_specs: List[Tuple[str, str]],
              manifest_path: str, out_path: str) -> int:
    labels = load_labels(os.path.join(HERE, "labels", "anchor50_human.json"))
    p_r2 = os.path.join(HERE, "labels", "anchor50_human_r2.json")
    labels_r2 = load_labels(p_r2) if os.path.exists(p_r2) else None

    db = SessionLocal()
    try:
        index = load_index(db)
    finally:
        db.close()
    evidences = _load_group_evidences(manifest_path)

    base_probe = os.path.join(base_dir, "aijm_caliber_probe.json")
    base_reqs_p = os.path.join(base_dir, "aijm_caliber_reqs.json")
    base_reqs = _read_json(base_reqs_p)
    base4 = _four_numbers(base_probe, base_reqs_p, labels, labels_r2)
    base_b, _ = _b_class(base_reqs)
    base_r20 = {r["组"]: r for r in _r20_rows(base_reqs)}

    rows: List[Dict[str, Any]] = []
    for vname, vdir in variant_specs:
        probe_p = os.path.join(vdir, "aijm_caliber_probe.json")
        reqs_p = os.path.join(vdir, "aijm_caliber_reqs.json")
        reqs = _read_json(reqs_p)
        four = _four_numbers(probe_p, reqs_p, labels, labels_r2)
        b_flipped, b_missing = _b_class(reqs)
        r20 = _r20_rows(reqs)
        f02 = next((r for r in r20 if r["组"] == _R20_GROUP), None)
        r20_regress = []
        for r in r20:
            b = base_r20.get(r["组"])
            if b and _rank(r["state"], r["score"]) < _rank(b["state"], b["score"]):
                r20_regress.append(
                    f"{r['组']}: {b['state']}/{b['score']}→{r['state']}/{r['score']}")
        audit = _flip_audit(base_reqs, reqs, index, evidences)
        rows.append({
            "变体": vname,
            **four,
            "B类": f"{b_flipped}/8" + (f"(缺{len(b_missing)})" if b_missing else ""),
            "R20前端02": f"{f02['state']}/{f02['score']}@{f02['tag']}" if f02 else None,
            "R20回满满足": bool(f02 and f02["state"] == "满足"),
            "R20其他变差": r20_regress or "无",
            "翻转": audit["分类计数"],
            "_audit": audit,
            "_r20": r20,
        })

    print("=" * 128)
    print("=== 立项卡 β 变体全表（四数口径同 α 实验，可直接对照）===")
    print("=" * 128)
    hdr = (f"{'变体':<24}{'未证明':>6}{'挂不上':>6}{'出分':>5}{'对外vs_r2':>12}"
           f"{'矩阵vs_r2':>12}{'矩阵vs合并':>12}{'ρ':>7}{'上限':>7}"
           f"{'B类':>6}{'R20前端02':<34}")
    print(hdr)
    print(f"{'基线(现制)':<24}"
          f"{base4['未证明']:>6}{base4['挂不上']:>6}{base4['出分组']:>5}"
          f"{base4['对外@PRD线_vs_r2']:>12}{base4['矩阵@PRD线_vs_r2']:>12}"
          f"{base4['矩阵_vs合并']:>12}{str(base4['ρ_vs合并']):>7}"
          f"{str(base4['可达上限_vs合并']):>7}{f'{base_b}/8':>6}"
          f"{'部分满足/2@React Native移动开发#150':<34}")
    print("-" * 128)
    for r in rows:
        a = r["翻转"]
        print(f"{r['变体']:<24}{r['未证明']:>6}{r['挂不上']:>6}{r['出分组']:>5}"
              f"{r['对外@PRD线_vs_r2']:>12}{r['矩阵@PRD线_vs_r2']:>12}"
              f"{r['矩阵_vs合并']:>12}{str(r['ρ_vs合并']):>7}"
              f"{str(r['可达上限_vs合并']):>7}{r['B类']:>6}"
              f"{str(r['R20前端02']):<34}")
    print()
    for r in rows:
        a = r["翻转"]
        print(f"—— {r['变体']}: R20其他变差 {r['R20其他变差']}；"
              f"翻转分类 {json.dumps({k: v for k, v in a.items() if v}, ensure_ascii=False)}")
        for d in r["_audit"]["明细"]:
            if d["类"] in ("真杀嫌疑", "假证明嫌疑", "假证明拆除"):
                print(f"   [{d['类']}] {d['组']} {d['req_code']}: "
                      f"{d['基线']} → {d['变体']} | 旧锚证据命中{d['旧锚证据命中数']}"
                      f"/新锚证据命中{d['新锚证据命中数']} | {d['text']}")

    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    Path(out_path).write_text(
        json.dumps(rows, ensure_ascii=False, indent=1, default=str),
        encoding="utf-8")
    print(f"\n全表已写入 {out_path}")
    return 0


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


def _flip_audit(base_reqs: List[Dict[str, Any]], new_reqs: List[Dict[str, Any]],
                index, evidences: Dict[str, List[str]]) -> Dict[str, Any]:
    base = {(r["组"], r["req_code"]): r for r in base_reqs}
    detail: List[Dict[str, Any]] = []
    cats = {"假证明拆除": 0, "真杀嫌疑": 0, "真证候选": 0, "假证明嫌疑": 0, "仅锚移": 0}
    for k, n in {(r["组"], r["req_code"]): r for r in new_reqs}.items():
        o = base.get(k)
        if o is None:
            continue
        so, sc = o.get("state"), n.get("state")
        po, pn = (so, o.get("score")), (sc, n.get("score"))
        tag_o, tag_n = o.get("tag_id"), n.get("tag_id")
        if po == pn and tag_o == tag_n:
            continue
        ro, rn = _rank(so, o.get("score")), _rank(sc, n.get("score"))
        quotes = evidences.get(k[0]) or []
        hits_o = _signal_hits_against(quotes, _all_signals(index, tag_o)) if tag_o else -1
        hits_n = _signal_hits_against(quotes, _all_signals(index, tag_n)) if tag_n else -1
        item = {
            "组": k[0], "req_code": k[1],
            "基线": f"{so}/{o.get('score')}@{o.get('tag_name')}#{tag_o}",
            "变体": f"{sc}/{n.get('score')}@{n.get('tag_name')}#{tag_n}",
            "旧锚证据命中数": hits_o, "新锚证据命中数": hits_n,
            "text": (n.get("text") or "")[:50],
        }
        if po != pn:
            if rn < ro:
                cat = "假证明拆除" if hits_o == 0 else "真杀嫌疑"
            else:
                cat = "真证候选" if hits_n > 0 else "假证明嫌疑"
        else:
            cat = "仅锚移"
        cats[cat] = cats.get(cat, 0) + 1
        item["类"] = cat
        if cat in ("真杀嫌疑", "假证明嫌疑"):
            item["旧锚证据摘录"] = [q[:60] for q in quotes[:8]]
        detail.append(item)
    return {"分类计数": cats, "明细": detail}


def main() -> int:
    ap = argparse.ArgumentParser(description="立项卡 β 离线实验（零模型调用）")
    sub = ap.add_subparsers(dest="mode", required=True)

    ap_c = sub.add_parser("census", help="前提检查 + 变体穷举（逐条重放检索）")
    ap_c.add_argument("--base-reqs", required=True, help="基线探针 reqs JSON")
    ap_c.add_argument("--manifest", default=os.path.join(
        HERE, "samples", "manifest_anchor50.json"))
    ap_c.add_argument("--out", required=True)

    ap_t = sub.add_parser("table", help="变体全表 + 翻转审计")
    ap_t.add_argument("--base", required=True, help="基线探针产物目录")
    ap_t.add_argument("--variant", action="append", default=[],
                      help="变体 目录（名字=产物目录），可多次")
    ap_t.add_argument("--manifest", default=os.path.join(
        HERE, "samples", "manifest_anchor50.json"))
    ap_t.add_argument("--out", required=True)

    args = ap.parse_args()
    if args.mode == "census":
        return run_census(args.base_reqs, args.manifest, args.out)

    specs = []
    for spec in args.variant:
        name, _, d = spec.partition("=")
        if not d:
            print(f"--variant 需要 名字=目录 形式，收到：{spec}")
            return 2
        specs.append((name, d))
    return run_table(args.base, specs, args.manifest, args.out)


if __name__ == "__main__":
    raise SystemExit(main())
