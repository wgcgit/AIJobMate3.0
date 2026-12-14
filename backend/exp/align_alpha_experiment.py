"""立项卡 α 离线实验 —— name 路径 covered_ratio 覆盖率口径怪癖：坏点普查 + 变体全表

## 背景（立项卡 α，`docs/V3.2-拍板执行-20261213.md` §二）

name 路径的 `covered_ratio` 在「查询整段包含核心词（词项 ⊇ 证据）」时给 1.000 同分
⇒ 对齐并列 ⇒ tie-break 实证救不动（波 2.5 Task 6a：15 条假证明、四个 B 靶全是跨分差压制）。
上次统计：595 条精确并列、290 条并列在 1.000。

本脚本两件事（全离线、零模型调用、只读）：

### `census` —— 怪癖复现与坏点清单

对 50 组锚定集的每条要求，用**生产同款** `VocabularyIndex.search`
（预对齐 family 粗筛 + 现制打分）重放检索，收：
- 顶分并列统计（并列条数 / 其中并列在 1.000 的条数）；
- 坏点清单：并列在 1.000 且 **胜出锚（tag_id 最小者）对查询零信号命中**、
  而并列对手里有信号命中 ≥1 的——即「证据在场的候选被 tag_id 运气压掉」的要求。

### `table` —— 变体全表（③项三条件逐列）

读每变体的探针产物（`caliber_probe.py --align-variant <旗> --out-dir <目录>`），
对照基线目录，逐变体给：

| 列 | 来源 | 对照（C 终态） |
|---|---|---|
| 未证明 / 挂不上 | reqs JSON | 663 / 90 |
| 出分组 / 对外@冻结PRD | probe JSON × `labels/anchor50_human.json` | 17 / 10=0.588 |
| 矩阵@冻结PRD（vs r2 / vs 合并） | probe JSON × r2 / 合并正本 | 31=0.620 / 28 |
| ρ / 可达上限（vs 合并） | 同上 | 0.741 / 0.720 |
| B 类 | reqs JSON × 8 条清单 | 7/8 |
| R20 回满 / #1347 接管 / 其余 R20 | reqs JSON R20 行 | 部分满足/2 @#150 |
| 翻转与真假审计 | 新旧 reqs + 证据机械命中 | 0 |

翻转审计的机械分类（**供人工复核，不替人拍板**）：
- 状态降级：旧锚信号**零**机械命中 ⇒ 「假证明拆除」（好）；有命中 ⇒ 「真杀嫌疑」⚠️
- 状态升级：新锚信号有机械命中 ⇒ 「真证候选」；零命中 ⇒ 「假证明嫌疑」⚠️

## 用法

```bash
cd backend
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/align_alpha_experiment.py census \
  --reqs /d/tmp/aijm_alpha/base/aijm_caliber_reqs.json --out /d/tmp/aijm_alpha/census.json
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/align_alpha_experiment.py table \
  --base /d/tmp/aijm_alpha/base \
  --variant lenpen_k1=/d/tmp/aijm_alpha/lenpen_k1 [ … ] \
  --out /d/tmp/aijm_alpha/table.json
```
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

from anchor_metrics import (  # noqa: E402  # 与刻度重校同款尺子
    BAND_LEVEL,
    DEFAULT_THRESHOLDS,
    assign_band,
    fit_thresholds,
    load_labels,
    spearman,
)
from scale_recal_experiment import (  # noqa: E402  # 冻结线/一致率/分位线复用
    COVERAGE_FLOOR,
    FROZEN_PRD_LINES,
    agreement_at,
    ceiling_fast,
    prd_percentile_lines,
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

_BAND_ORDER = ["不匹配", "一般", "良好", "优秀"]

#: B 类 8 条（与 `exp/recheck_b_class.py` 同一份清单）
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

#: 状态强弱序（翻转分类用；与 flip_audit_wave2 同款）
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


def _read_json(path: str):
    return json.loads(Path(path).read_text(encoding="utf-8"))


# ---------------------------------------------------------------- census


def run_census(reqs_path: str, manifest_path: str, out_path: str,
               variants: Optional[List[str]] = None) -> int:
    """怪癖复现：生产同款检索重放 ⇒ 顶分并列统计 + 坏点清单（可多变体对照）。

    variants 给定时（含基线 None），逐旗重跑同一批查询的检索重放，
    输出每旗的并列/怪癖/坏点计数 —— 「怪癖拆除」的量化面。
    """
    from app.core.config import settings
    from app.services.vocabulary import resolve_align_variant

    rows = _read_json(reqs_path)
    manifest = _read_json(manifest_path)
    manifest_dir = Path(manifest_path).resolve().parent
    inputs = manifest["inputs"]

    db = SessionLocal()
    try:
        index = load_index(db)
        # 预对齐的结构化要求（缓存 ⇒ 零模型）：family_id / capability 都是挂靠前的
        pre: Dict[Tuple[str, str], Any] = {}
        for item in inputs:
            name = item["name"]
            jd_text = (manifest_dir / item["jd"]).resolve().read_text(encoding="utf-8")
            s = SessionLocal()
            try:
                reqs = load_jd_requirements(s, jd_hash(jd_text))
            finally:
                s.close()
            for r in reqs:
                pre[(name, r.req_code)] = r
    finally:
        db.close()

    # 预先解析好每行的查询串（与旗无关）
    plans: List[Tuple[Dict[str, Any], str, Any]] = []
    for row in rows:
        key = (row["组"], row["req_code"])
        r = pre.get(key)
        if r is None:
            continue
        query = retrieval_query(r.capability, r.text)
        if not query.strip():
            continue
        plans.append((row, query, r))

    def census_one(tag: Optional[str]) -> Dict[str, Any]:
        resolve_align_variant(tag)   # 未知旗名 ⇒ 这里就抛错
        settings.ALIGN_SCORE_VARIANT = tag
        n_quirk_top = n_tie = n_tie_quirk = 0
        bad_points: List[Dict[str, Any]] = []
        quirk_anchors: List[Dict[str, Any]] = []
        for row, query, r in plans:
            top, _trace = index.search(query, family=r.family_id, top_k=8)
            if not top or top[0].score <= 0:
                continue
            nq = normalize_for_match(query)
            terms = query_terms(nq)
            top_score = top[0].score
            tie = [c for c in top if c.score == top_score]
            infos = []
            for c in tie:
                entry = index.by_id.get(c.tag_id)
                if entry is None:
                    continue
                ratio = (covered_ratio(nq, entry.norm_core, terms)
                         if entry.norm_core else 0.0)
                sig_hits = sum(
                    1 for sg in entry.norm_signals
                    if sg and signal_matches(nq, sg, terms)
                )
                infos.append({
                    "tag_id": c.tag_id, "tag_name": c.tag_name, "type": c.match_type,
                    "ratio": round(ratio, 6), "sig_hits": sig_hits,
                    "core": entry.norm_core,
                })
            is_quirk_top = top_score >= 1.0 - 1e-9 and any(
                i["type"] == "name" and i["ratio"] >= 1.0 - 1e-9 for i in infos
            )
            if len(tie) >= 2:
                n_tie += 1
                if is_quirk_top:
                    n_tie_quirk += 1
            if is_quirk_top:
                n_quirk_top += 1
                winner = infos[0]     # 排序键 (-score, tag_id) ⇒ 首位 = tag_id 最小
                quirk_anchors.append({
                    "组": row["组"], "req_code": row["req_code"],
                    "query": query[:60],
                    "胜出": f"{winner['tag_name']}#{winner['tag_id']}",
                    "胜出信号命中": winner["sig_hits"],
                    "并列数": len(tie),
                    "并列对手": [
                        f"{i['tag_name']}#{i['tag_id']}(信号{i['sig_hits']})"
                        for i in infos[1:]
                    ],
                })
                if winner["sig_hits"] == 0 and any(i["sig_hits"] > 0 for i in infos[1:]):
                    bad_points.append({
                        "组": row["组"], "req_code": row["req_code"],
                        "text": row.get("text"),
                        "query": query,
                        "state": row.get("state"), "score": row.get("score"),
                        "胜出锚": f"{winner['tag_name']}#{winner['tag_id']}",
                        "证据在场的对手": [
                            f"{i['tag_name']}#{i['tag_id']}(信号{i['sig_hits']})"
                            for i in infos[1:] if i["sig_hits"] > 0
                        ],
                    })
        return {
            "旗": tag or "None(现制)",
            "顶分并列数": n_tie,
            "顶分为怪癖1.000数": n_quirk_top,
            "怪癖1.000并列数": n_tie_quirk,
            "坏点数": len(bad_points),
            "坏点清单": bad_points,
            "怪癖锚全清单": quirk_anchors,
        }

    flags = variants if variants is not None else [None]
    results = []
    for v in flags:
        res = census_one(v)
        results.append(res)
        # 逐旗落打印（unbuffered 场景下崩溃也能看到跑到哪了）
        print(f"[{res['旗']}] 顶分并列 {res['顶分并列数']}；"
              f"怪癖 1.000 顶分 {res['顶分为怪癖1.000数']} / "
              f"并列 {res['怪癖1.000并列数']}；坏点 {res['坏点数']}", flush=True)
    out = {
        "方法注": "生产同款 search 重放（预对齐 family 粗筛，top_k=8 截断内的顶分并列）",
        "重放行数": len(plans),
        "逐旗": results,
    }
    if len(results) == 1:
        out.update(results[0])
    Path(out_path).write_text(
        json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"明细已写入 {out_path}")
    return 0


# ---------------------------------------------------------------- table


def _four_numbers(probe_path: str, reqs_path: str, labels, labels_r2) -> Dict[str, Any]:
    """四数 + ρ/上限。

    ⚠️ 口径（2026-12-14 台账勘误钉死）：四数对照的「对外 0.588 / 矩阵 0.620」
    = PRD 冻结分位线 vs **标注者2**（anchor50_human_r2.json）；
    判决三数（ρ / 可达上限 / 矩阵 vs 合并）= vs **合并正本**。
    """
    probe = _read_json(probe_path)
    reqs = _read_json(reqs_path)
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
    db = SessionLocal()
    out: Dict[str, List[str]] = {}
    try:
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
                # 与判定层 evidence_haystack 同款：原文 + action + tech
                hay = " ".join(filter(None, [
                    getattr(ev, "raw_quote", "") or "",
                    getattr(ev, "action", "") or "",
                    getattr(ev, "tech", "") or "",
                ]))
                if hay:
                    quotes.append(hay)
            out[name] = quotes
    finally:
        db.close()
    return out


def _signal_hits_against(quotes: List[str], signals: List[str]) -> int:
    """证据侧机械命中数：有多少条证据命中信号集（任一信号）。

    与判定层同款口径：整段归一 + signal_matches（词项级）。
    """
    n = 0
    for q in quotes:
        hay = normalize_for_match(q or "")
        if not hay:
            continue
        if any(s and signal_matches(hay, normalize_for_match(s)) for s in signals):
            n += 1
    return n


def _flip_audit(base_reqs: List[Dict[str, Any]], new_reqs: List[Dict[str, Any]],
                index, evidences: Dict[str, List[str]]) -> Dict[str, Any]:
    base = {(r["组"], r["req_code"]): r for r in base_reqs}
    detail: List[Dict[str, Any]] = []
    cats = {"假证明拆除": 0, "真杀嫌疑": 0, "真证候选": 0, "假证明嫌疑": 0,
            "仅锚移": 0}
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
        sig_o = _all_signals(index, tag_o)
        sig_n = _all_signals(index, tag_n)
        hits_o = _signal_hits_against(quotes, sig_o) if tag_o else -1
        hits_n = _signal_hits_against(quotes, sig_n) if tag_n else -1
        item = {
            "组": k[0], "req_code": k[1],
            "基线": f"{so}/{o.get('score')}@{o.get('tag_name')}#{tag_o}",
            "变体": f"{sc}/{n.get('score')}@{n.get('tag_name')}#{tag_n}",
            "旧锚证据命中数": hits_o, "新锚证据命中数": hits_n,
            "text": (n.get("text") or "")[:50],
        }
        if po != pn:
            # 状态/分数翻转：降级看旧锚有没有证据在场（有 = 真杀嫌疑）；
            # 升级看新锚有没有证据在场（无 = 假证明嫌疑）。
            if rn < ro:
                cat = "假证明拆除" if hits_o == 0 else "真杀嫌疑"
            else:
                cat = "真证候选" if hits_n > 0 else "假证明嫌疑"
        else:
            cat = "仅锚移"
        cats[cat] = cats.get(cat, 0) + 1
        item["类"] = cat
        if cat in ("真杀嫌疑", "假证明嫌疑"):
            item["旧锚证据摘录"] = [
                q[:60] for q in quotes[:8]]
        detail.append(item)
    return {"分类计数": cats, "明细": detail}


def _all_signals(index, tag_id) -> List[str]:
    """对齐层回填给要求的全量信号集（required_signals + 标准名 + 同义词）。"""
    entry = index.by_id.get(tag_id)
    if entry is None:
        return []
    out: List[str] = []
    for s in list(entry.required_signals) + [entry.name] + list(entry.synonyms):
        if s and s not in out:
            out.append(s)
    return out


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

    rows: List[Dict[str, Any]] = []
    for vname, vdir in variant_specs:
        probe_p = os.path.join(vdir, "aijm_caliber_probe.json")
        reqs_p = os.path.join(vdir, "aijm_caliber_reqs.json")
        reqs = _read_json(reqs_p)
        four = _four_numbers(probe_p, reqs_p, labels, labels_r2)
        b_flipped, b_missing = _b_class(reqs)
        r20 = _r20_rows(reqs)
        audit = _flip_audit(base_reqs, reqs, index, evidences)
        # R20 三查
        f02 = next((r for r in r20 if r["组"] == "前端开发_02_same_05_frontend"), None)
        r20_regress = []
        base_r20 = {(r["组"]): r for r in _r20_rows(base_reqs)}
        for r in r20:
            b = base_r20.get(r["组"])
            if b and _rank(r["state"], r["score"]) < _rank(b["state"], b["score"]):
                r20_regress.append(f"{r['组']}: {b['state']}/{b['score']}→{r['state']}/{r['score']}")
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
    print("=== 立项卡 α 变体全表（③项三条件：①怪癖拆除/R05类错挂消失 ②R20回满 ③四数与B类无净害）===")
    print("    四数口径：对外/矩阵 vs r2 @PRD冻结分位线（=台账对照）；ρ/上限/括号 = vs 合并正本")
    print("=" * 128)
    hdr = (f"{'变体':<14}{'未证明':>6}{'挂上':>5}{'出分':>4}{'对外vs_r2':>12}"
           f"{'矩阵vs_r2':>12}{'矩阵vs合并':>12}{'ρ':>7}{'上限':>7}"
           f"{'B类':>6}{'R20前端02':<32}{'真杀⚠':>5}{'假证⚠':>5}")
    print(hdr)
    print(f"{'基线(现制)':<14}"
          f"{base4['未证明']:>6}{base4['挂不上']:>5}{base4['出分组']:>4}"
          f"{base4['对外@PRD线_vs_r2']:>12}{base4['矩阵@PRD线_vs_r2']:>12}"
          f"{base4['矩阵_vs合并']:>12}{str(base4['ρ_vs合并']):>7}"
          f"{str(base4['可达上限_vs合并']):>7}{f'{base_b}/8':>6}"
          f"{'部分满足/2@React Native移动开发#150':<32}{0:>5}{0:>5}")
    print("-" * 128)
    for r in rows:
        a = r["翻转"]
        print(f"{r['变体']:<14}{r['未证明']:>6}{r['挂不上']:>5}{r['出分组']:>4}"
              f"{r['对外@PRD线_vs_r2']:>12}{r['矩阵@PRD线_vs_r2']:>12}"
              f"{r['矩阵_vs合并']:>12}{str(r['ρ_vs合并']):>7}"
              f"{str(r['可达上限_vs合并']):>7}{r['B类']:>6}"
              f"{str(r['R20前端02']):<32}"
              f"{a.get('真杀嫌疑', 0):>5}{a.get('假证明嫌疑', 0):>5}")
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

    Path(out_path).write_text(
        json.dumps(rows, ensure_ascii=False, indent=1, default=str),
        encoding="utf-8")
    print(f"\n全表已写入 {out_path}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="立项卡 α 离线实验（零模型调用）")
    sub = ap.add_subparsers(dest="mode", required=True)

    ap_c = sub.add_parser("census", help="怪癖复现 + 坏点清单（可多变体对照）")
    ap_c.add_argument("--reqs", required=True, help="基线探针 reqs JSON")
    ap_c.add_argument("--manifest", default=os.path.join(
        HERE, "samples", "manifest_anchor50.json"))
    ap_c.add_argument("--out", required=True)
    ap_c.add_argument("--variants", default="",
                      help="逗号分隔的旗名（含基线写法：先 None 再各旗，"
                           "如 'None,f1,lenpen_k1'）；缺省 = 只跑基线 None")

    ap_t = sub.add_parser("table", help="变体全表 + 翻转审计")
    ap_t.add_argument("--base", required=True, help="基线探针产物目录")
    ap_t.add_argument("--variant", action="append", default=[],
                      help="变体 目录（名字=产物目录），可多次")
    ap_t.add_argument("--manifest", default=os.path.join(
        HERE, "samples", "manifest_anchor50.json"))
    ap_t.add_argument("--out", required=True)

    args = ap.parse_args()
    if args.mode == "census":
        variants = None
        if args.variants:
            variants = [None if v.strip().upper() == "NONE" else v.strip()
                        for v in args.variants.split(",") if v.strip()]
        return run_census(args.reqs, args.manifest, args.out, variants)
    specs = []
    for spec in args.variant:
        name, _, d = spec.partition("=")
        if not d:
            print(f"--variant 需要 名字=目录 形式，收到：{spec}")
            return 2
        specs.append((name, d))
    if not specs:
        print("至少给一个 --variant 名字=目录")
        return 2
    return run_table(args.base, specs, args.manifest, args.out)


if __name__ == "__main__":
    raise SystemExit(main())
