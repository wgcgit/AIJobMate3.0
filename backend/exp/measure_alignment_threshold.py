"""signal 挂靠门槛 1 vs 2 的离线实测（零模型调用）—— 波 1 Task 7

## 量什么 ✓ ✓

同一条链路（`exp/caliber_probe.py` 的探针类，原实现一行不改）在
`SIGNAL_ALIGNMENT_MIN_HITS = 1 / = 2` 两档下各跑一遍 50 组锚定集 ⇒ 对比：

- **未证明**（state == 简历未证明 的要求条数）
- **挂不上**（对齐阶段没挂上词表的要求条数）
- **出分组**（对外分非 None 的组数，覆盖度护栏 0.60 在场）
- **对外 PRD 一致率 / 矩阵 PRD 一致率**（PRD 分位线 57.65/45.15/33.14，
  人侧标签 `exp/labels/anchor50_model_side.json`，算法同 `exp/variant_matrix.py`）

## 上线判据（计划写死，不许软化）✓ ✓

阈值 2 相对阈值 1 —— **未证明下降 ≥40 且 出分组 ≥19 且 未对齐条数 ≤160**
⇒ 翻默认 2；任一不满足 ⇒ 保持 1（规则侧不上）。

波 1 备选判据（灰区协议用，只报告不拍板）：
出分组 ≥19 且 双 PRD 一致率不降 且 新增改善翻转零假证明。

## 校验 ✓ ✓

**阈值 1 腿必须与探针 b4 产物逐位一致**（`%TEMP%/aijm_caliber/aijm_caliber_reqs.json`，
基线 未证明 635 / 挂不上 100 / 出分组 19 / 对外 0.474 / 矩阵 0.560）——
逐条对不上就不出判据（exit 2），先修再比 ✓ ✓。

## 用法 ✓ ✓

```bash
cd backend
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/measure_alignment_threshold.py [--limit 2]
```

⚠️ 零模型调用：上游（结构化 + 抽证）走 `model_input_cache`，判定走纯计算路径 ✓ ✓。
⚠️ 没缓存的组会被跳过（同探针）⇒ 阈值 1 / 2 两腿必须跳过同一批组才可比 ✓ ✓。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HERE = Path(__file__).parent
TMP = Path(os.path.expandvars(r"%TEMP%")) / "aijm_caliber"

MANIFEST_PATH = HERE / "samples" / "manifest_anchor50.json"
LABELS_PATH = HERE / "labels" / "anchor50_model_side.json"
#: 探针 b4 产物（阈值 1 的既有实测）—— 校验基准 ✓ ✓
B4_REQS_PATH = TMP / "aijm_caliber_reqs.json"
OUT_PATH = TMP / "aijm_threshold_1v2.json"

_ORDER = ["不匹配", "一般", "良好", "优秀"]
#: PRD 分位线（`exp/variant_matrix.py` 同款）✓ ✓
PRD_LINES = {"优秀": 57.65, "良好": 45.15, "一般": 33.14}


def _read(path: str) -> str:
    return Path(path).read_text(encoding="utf-8")


def _resolve(manifest_dir: Path, path: str) -> str:
    p = Path(path)
    if p.is_absolute():
        return str(p)
    return str((manifest_dir / p).resolve())


def run_pass(min_hits: int, index, limit: int = 0) -> Tuple[List[dict], List[dict]]:
    """给定门槛跑一遍 50 组 ⇒ (每组汇总, 每条要求记录)。

    ⚠️ 复用探针的判定与聚合（`exp/caliber_probe.py` 的 `_Probe` 类）✓ ✓
    —— 对齐 / 判定 / 聚合走的都是原实现，只在接缝上截数据 ✓ ✓。
    阈值旋钮在 `_score_pool` 里是**调用时读**（`settings.SIGNAL_ALIGNMENT_MIN_HITS`），
    ⇒ 进程内换档即生效，不需要重建词表 ✓ ✓。
    """
    from app.core.config import settings
    from app.db.database import SessionLocal
    from app.services import analysis as analysis_mod
    from exp import caliber_probe as probe_mod

    old_hits = settings.SIGNAL_ALIGNMENT_MIN_HITS
    settings.SIGNAL_ALIGNMENT_MIN_HITS = min_hits
    # 探针的 FAST 模式：只跑现状、不跑备选尺子 ⇒ 与 b4 跑法一致 ✓ ✓
    old_fast = probe_mod.FAST
    probe_mod.FAST = True
    analysis_mod.settings.PER_ITEM_MODEL_JUDGING = False  # 纯计算路径 ⇒ 零模型调用

    from app.services.llm import LLMClient
    from app.services.analysis import run_analysis, resume_hash
    from app.services.input_cache import load_jd_requirements, load_resume_evidences
    from app.services.structuring import jd_hash

    manifest = json.loads(_read(str(MANIFEST_PATH)))
    manifest_dir = MANIFEST_PATH.resolve().parent
    inputs = manifest["inputs"][:limit] if limit else manifest["inputs"]

    rows: List[dict] = []
    skipped: List[str] = []
    all_reqs: List[dict] = []
    try:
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

            probe = probe_mod._Probe()
            probe._index = index  # 供 `_signals_of` 用
            orig_align = analysis_mod.align_requirements
            orig_judge = analysis_mod.judge_requirement
            orig_agg = analysis_mod.aggregate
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
            n_unproven = sum(1 for st, _ in probe.actual.values()
                             if st == "简历未证明")
            for rc, st_sc in probe.actual.items():
                det = dict(probe.req_detail.get(rc, {}))
                det.update({
                    "组": name, "req_code": rc,
                    "state": st_sc[0], "score": st_sc[1],
                    "is_gate": probe.is_gate.get(rc, False),
                    "gate_state": probe.gate_state.get(rc),
                })
                all_reqs.append(det)
            # 矩阵分 = 摘掉覆盖度护栏重聚合（探针 rescore_raw("c")）✓ ✓
            matrix_score = probe.rescore_raw("c")
            rows.append({
                "name": name,
                "要求数": n_total,
                "挂上词表": n_aligned,
                "挂不上": n_total - n_aligned,
                "未证明": n_unproven,
                "现状分数": result.aggregate.score if result.aggregate else None,
                "矩阵分": matrix_score,
            })
            print(f"[门槛{min_hits}][{name}] 要求 {n_total}"
                  f"（词表 {n_aligned} / 挂不上 {n_total - n_aligned}）"
                  f" 未证明 {n_unproven} ⇒ 对外 {rows[-1]['现状分数']}"
                  f" / 矩阵 {matrix_score}", flush=True)
    finally:
        settings.SIGNAL_ALIGNMENT_MIN_HITS = old_hits
        probe_mod.FAST = old_fast

    print(f"[门槛{min_hits}] 有缓存并跑完的组：{len(rows)}　跳过：{len(skipped)}",
          flush=True)
    if skipped:
        print(f"[门槛{min_hits}] 跳过：{skipped}", flush=True)
    return rows, all_reqs


def totals(rows: List[dict], reqs: List[dict]) -> dict:
    """一张腿的四个数 + 两个一致率 ✓ ✓。"""
    un = sum(r["未证明"] for r in rows)
    unaligned = sum(r["挂不上"] for r in rows)
    scored_out = sum(1 for r in rows if r["现状分数"] is not None)
    scored_mx = sum(1 for r in rows if r["矩阵分"] is not None)
    out_prd = prd_agreement(rows, "现状分数")
    mx_prd = prd_agreement(rows, "矩阵分")
    return {
        "未证明": un,
        "挂不上": unaligned,
        "出分组_对外": scored_out,
        "出分组_矩阵": scored_mx,
        "对外PRD": out_prd,
        "矩阵PRD": mx_prd,
    }


def _labels() -> Dict[str, dict]:
    with open(LABELS_PATH, encoding="utf-8") as f:
        return {x["name"]: x for x in (json.load(f).get("labels") or [])}


def assign_band(score: Optional[float]) -> Optional[str]:
    if score is None:
        return None
    for name in ("优秀", "良好", "一般"):
        if score >= PRD_LINES[name]:
            return name
    return "不匹配"


def prd_agreement(rows: List[dict], key: str) -> dict:
    """对外/矩阵 PRD 一致率（算法同 `exp/variant_matrix.py` 的 evaluate）✓ ✓。"""
    labels = _labels()
    agree = higher = lower = n = 0
    scored = 0
    for r in rows:
        sc = r.get(key)
        if sc is None:
            continue
        scored += 1
        band = assign_band(sc)
        mine = (labels.get(r["name"]) or {}).get("band")
        if not band or not mine:
            continue
        n += 1
        if band == mine:
            agree += 1
        elif _ORDER.index(band) > _ORDER.index(mine):
            higher += 1
        else:
            lower += 1
    return {
        "出分组": scored, "可比组数": n, "一致": agree,
        "一致率": (agree / n) if n else None,
        "产品更高": higher, "产品更低": lower,
    }


def validate_leg1(reqs1: List[dict], groups: Optional[set] = None) -> Tuple[bool, str]:
    """阈值 1 腿 vs 探针 b4 产物逐条校验 ✓ ✓。

    对 (组, req_code) 比 state / score / 挂上词表 / tag_id / 挂靠依据 / 挂靠方式。
    `groups` 给定时（--limit 冒烟）只比这些组，但消息里注明是子集校验。
    """
    if not B4_REQS_PATH.exists():
        return False, f"找不到 b4 产物 {B4_REQS_PATH} —— 先跑 exp/caliber_probe.py --fast"
    b4 = json.loads(B4_REQS_PATH.read_text(encoding="utf-8"))
    b4_map = {(r["组"], r["req_code"]): r for r in b4}
    my_map = {(r["组"], r["req_code"]): r for r in reqs1}
    subset = ""
    if groups is not None:
        b4_map = {k: v for k, v in b4_map.items() if k[0] in groups}
        subset = f"（子集校验：只比 {len(groups)} 组）"
    if set(b4_map) != set(my_map):
        only_b4 = sorted(set(b4_map) - set(my_map))[:5]
        only_my = sorted(set(my_map) - set(b4_map))[:5]
        return False, (f"要求集合不一致：b4 {len(b4_map)} 条 / 本次 {len(my_map)} 条"
                       f"（只在 b4：{only_b4}…；只在本次：{only_my}…）")
    fields = ("state", "score", "挂上词表", "tag_id", "tag_name",
              "挂靠依据", "挂靠方式")
    diffs = []
    for k, b in b4_map.items():
        m = my_map[k]
        for f in fields:
            if b.get(f) != m.get(f):
                diffs.append(f"{k[0]}/{k[1]}: {f} b4={b.get(f)!r} 本次={m.get(f)!r}")
    if diffs:
        return False, f"逐条不一致 {len(diffs)} 处（前 10）：" + "；".join(diffs[:10])
    return True, (f"阈值 1 腿与 b4 产物 {len(b4_map)} 条要求逐位一致 ✓ {subset}")


def flip_audit(reqs1: List[dict], reqs2: List[dict]) -> dict:
    """门槛 1 → 2 的逐条翻转审计 ✓ ✓。

    分类：挂靠变化（挂上↔挂不上、换标签）、状态变化（改善=脱离未证明、
    退行=跌回未证明）、假证明疑点（改善翻转里挂靠依据是泛用词单命中的）。
    """
    m1 = {(r["组"], r["req_code"]): r for r in reqs1}
    m2 = {(r["组"], r["req_code"]): r for r in reqs2}
    aligned_loss = aligned_gain = tag_change = 0
    state_change = improve = regress = 0
    same = 0
    improve_list: List[dict] = []
    regress_list: List[dict] = []
    matchtype_change_list: List[dict] = []
    for k, a in m1.items():
        b = m2[k]
        a_al, b_al = a["挂上词表"], b["挂上词表"]
        if a_al and not b_al:
            aligned_loss += 1
        elif b_al and not a_al:
            aligned_gain += 1
        if a_al and b_al and a.get("tag_id") != b.get("tag_id"):
            tag_change += 1
        if (a_al and b_al and a.get("tag_id") == b.get("tag_id")
                and (a.get("挂靠方式"), a.get("挂靠依据"))
                != (b.get("挂靠方式"), b.get("挂靠依据"))):
            matchtype_change_list.append({
                "组": k[0], "req_code": k[1], "text": a.get("text"),
                "t1": f"{a.get('挂靠方式')}:{a.get('挂靠依据')}",
                "t2": f"{b.get('挂靠方式')}:{b.get('挂靠依据')}",
            })
        if a["state"] != b["state"] or a["score"] != b["score"]:
            state_change += 1
            if a["state"] == "简历未证明" and b["state"] != "简历未证明":
                improve += 1
                improve_list.append({
                    "组": k[0], "req_code": k[1], "text": a.get("text"),
                    "t1_state": a["state"], "t2_state": b["state"],
                    "t2_score": b["score"],
                    "t2_挂上词表": b["挂上词表"],
                    "t2_挂靠方式": b.get("挂靠方式"),
                    "t2_挂靠依据": b.get("挂靠依据"),
                    "t2_挂靠说明": b.get("挂靠说明"),
                    "t2_tag_name": b.get("tag_name"),
                })
            elif a["state"] != "简历未证明" and b["state"] == "简历未证明":
                regress += 1
                regress_list.append({
                    "组": k[0], "req_code": k[1], "text": a.get("text"),
                    "t1_state": a["state"], "t1_score": a["score"],
                    "t1_挂靠方式": a.get("挂靠方式"),
                    "t1_挂靠依据": a.get("挂靠依据"),
                })
            else:
                pass  # 同为已证明但档位/分数动了 —— 也算 state_change 的一部分
        else:
            same += 1
    return {
        "要求总数": len(m1),
        "状态或分数变化": state_change,
        "维持不变": same,
        "挂靠丢失（挂上→挂不上）": aligned_loss,
        "挂靠新增（挂不上→挂上）": aligned_gain,
        "换标签（都挂上，标签变了）": tag_change,
        "同标签换挂靠路径": len(matchtype_change_list),
        "状态改善（脱离未证明）": improve,
        "状态退行（跌回未证明）": regress,
        "改善清单": improve_list,
        "退行清单": regress_list,
        "同标签换路径清单": matchtype_change_list[:50],
    }


def fmt_prd(p: dict) -> str:
    rate = p["一致率"]
    return f"{rate:.3f} ({p['一致']}/{p['可比组数']})" if rate is not None else "—"


def main() -> int:
    ap = argparse.ArgumentParser(description="signal 挂靠门槛 1 vs 2 离线实测")
    ap.add_argument("--limit", type=int, default=0,
                    help="只跑前 N 组（冒烟用）；全量 50 组不加此参")
    ap.add_argument("--skip-validate", action="store_true",
                    help="跳过阈值 1 腿的 b4 校验（冒烟模式用）")
    args = ap.parse_args()

    from app.services.vocabulary_loader import load_index
    from app.db.database import SessionLocal

    db = SessionLocal()
    try:
        index = load_index(db, with_vectors=False)
    finally:
        db.close()
    print(f"词表条目 {len(index)}（含波 1 覆盖层，同一份索引两条腿共用）", flush=True)

    # ---- 两条腿 ----
    rows1, reqs1 = run_pass(1, index, limit=args.limit)
    rows2, reqs2 = run_pass(2, index, limit=args.limit)

    if {(r["name"]) for r in rows1} != {(r["name"]) for r in rows2}:
        print("⚠️ 两腿跳过的组不一致 —— 不可比，先修缓存再跑", flush=True)
        return 2

    t1, t2 = totals(rows1, reqs1), totals(rows2, reqs2)
    audit = flip_audit(reqs1, reqs2)

    # ---- 阈值 1 腿校验（对 b4 产物）----
    leg_groups = {r["name"] for r in rows1} if args.limit else None
    ok, msg = (True, "冒烟模式，跳过校验") if args.skip_validate \
        else validate_leg1(reqs1, groups=leg_groups)
    print(flush=True)
    print("=" * 72, flush=True)
    print(f"校验（阈值 1 腿 vs 探针 b4）：{msg}", flush=True)

    if not ok:
        print("阈值 1 腿复现不了基线 ⇒ 不出判据，先修再比 ✓ ✗", flush=True)
        return 2

    # ---- 决策表 ----
    print("-" * 72, flush=True)
    print(f"阈值1: 未证明 {t1['未证明']} ｜ 挂不上 {t1['挂不上']}"
          f" ｜ 出分组 {t1['出分组_对外']}（矩阵 {t1['出分组_矩阵']}）"
          f" ｜ 对外 PRD {fmt_prd(t1['对外PRD'])}"
          f" ｜ 矩阵 PRD {fmt_prd(t1['矩阵PRD'])}", flush=True)
    print(f"阈值2: 未证明 {t2['未证明']} ｜ 挂不上 {t2['挂不上']}"
          f" ｜ 出分组 {t2['出分组_对外']}（矩阵 {t2['出分组_矩阵']}）"
          f" ｜ 对外 PRD {fmt_prd(t2['对外PRD'])}"
          f" ｜ 矩阵 PRD {fmt_prd(t2['矩阵PRD'])}", flush=True)
    drop = t1["未证明"] - t2["未证明"]
    c1 = drop >= 40
    c2 = t2["出分组_对外"] >= 19
    c3 = t2["挂不上"] <= 160
    plan_pass = c1 and c2 and c3
    print("-" * 72, flush=True)
    print(f"上线判据（计划写死）：未证明下降≥40（实际{'+' if drop >= 0 else ''}{drop}："
          f"{'✓' if c1 else '✗'}）"
          f" 且 出分组≥19（实际 {t2['出分组_对外']}：{'✓' if c2 else '✗'}）"
          f" 且 挂不上≤160（实际 {t2['挂不上']}：{'✓' if c3 else '✗'}）"
          f" ⇒ {'通过 ⇒ 翻默认 2' if plan_pass else '不通过 ⇒ 保持 1'}", flush=True)

    # ---- 波 1 备选判据（灰区协议：只报告，不拍板）----
    a1 = t2["出分组_对外"] >= 19
    out_no_drop = (t2["对外PRD"]["一致率"] is not None
                   and t1["对外PRD"]["一致率"] is not None
                   and t2["对外PRD"]["一致率"] >= t1["对外PRD"]["一致率"])
    mx_no_drop = (t2["矩阵PRD"]["一致率"] is not None
                  and t1["矩阵PRD"]["一致率"] is not None
                  and t2["矩阵PRD"]["一致率"] >= t1["矩阵PRD"]["一致率"])
    print(f"波 1 备选判据（灰区协议）：出分组≥19：{'✓' if a1 else '✗'}"
          f" ｜ 对外PRD不降（{fmt_prd(t1['对外PRD'])} → {fmt_prd(t2['对外PRD'])}）："
          f"{'✓' if out_no_drop else '✗'}"
          f" ｜ 矩阵PRD不降（{fmt_prd(t1['矩阵PRD'])} → {fmt_prd(t2['矩阵PRD'])}）："
          f"{'✓' if mx_no_drop else '✗'}"
          f" ｜ 改善翻转 {audit['状态改善（脱离未证明）']} 条（零假证明待人工裁决，清单已落盘）",
          flush=True)

    # ---- 翻转审计摘要 ----
    print("-" * 72, flush=True)
    print(f"翻转审计（门槛 1 → 2，共 {audit['要求总数']} 条）：", flush=True)
    for k in ("状态或分数变化", "维持不变", "挂靠丢失（挂上→挂不上）",
              "挂靠新增（挂不上→挂上）", "换标签（都挂上，标签变了）",
              "同标签换挂靠路径", "状态改善（脱离未证明）",
              "状态退行（跌回未证明）"):
        print(f"  {k}：{audit[k]}", flush=True)

    out = {
        "阈值1": {**t1, "rows": rows1},
        "阈值2": {**t2, "rows": rows2},
        "校验": msg,
        "上线判据": {"未证明下降": drop, "c1_降≥40": c1, "c2_出分组≥19": c2,
                    "c3_挂不上≤160": c3, "通过": plan_pass},
        "波1备选判据": {"出分组≥19": a1, "对外PRD不降": out_no_drop,
                       "矩阵PRD不降": mx_no_drop,
                       "改善翻转数": audit["状态改善（脱离未证明）"]},
        "翻转审计": audit,
    }
    OUT_PATH.write_text(json.dumps(out, ensure_ascii=False, indent=1),
                        encoding="utf-8")
    print(flush=True)
    print(f"明细已写入 {OUT_PATH}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
