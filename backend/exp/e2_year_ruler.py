# -*- coding: utf-8 -*-
"""**E-2 的尺子级模拟**（只读）⇒ 「E-2 上了以后，一致率/假升/假杀会变成什么样」✓✓

## 它回答什么 ✓✓

§18 的模拟只到**行级**（「这 37 行救得回来吗」）⇒ ⇒ **还差「组级」**：
一条年限行从「简历未证明」变成「满足」⇒ **它会被计入已判定集** ⇒ **覆盖度与分数都会变** ⇒
⇒ ⇒ **档位会变、假升/假杀会变** ⇒ ⇒ **必须整组重算才能下结论** ✓✓

⇒ ⇒ 本脚本**复用现成口径**（`exp/ab_binding_compare.py::score_rows` / `metrics`，
分数口径 = 定稿格六件 γ=0，档位线 = `PAIRED_BAND_LINES['coverage_product']`）⇒ **不重写尺子** ✓✓

## ⚠️ 口径纪律 ✓✓

* **判据/档位线/护栏/标签一律不动** ⇒ ⇒ 本脚本只改**年限类 must 行**的状态与分数 ✓✓
* **「年限通过时的分数」是个待拍项** ⇒ ⇒ 本脚本**一次跑多个候选口径**
  （固定 5 / 固定 3 / 同组同标签满足行中位数 / 同组满足行中位数）⇒ ⇒ **给主理人看读数再拍** ✓✓✓
* **对账**：基线臂必须与冻结件**逐位相同**（差 > 1e-6 ⇒ 硬停）⇒ ⇒ 否则不是同一格口径 ✓✓
* **只读**：不写库、不改产品代码、不改尺子本身 ✓✓

## 用法 ✓✓

```bash
cd backend
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/e2_year_ruler.py \
  --probe "DW40=<绝对路径>/aijm_caliber_reqs.json" \
  --labels "DW40=exp/labels/dw40_blind.json" \
  --manifest "DW40=exp/samples/manifest_dw40.json" \
  --probe "留出集81=<绝对路径>/aijm_caliber_reqs.json" \
  --labels "留出集81=exp/labels/holdout81_blind.json" \
  --manifest "留出集81=exp/samples/manifest_holdout81.json" \
  --freeze "留出集81=exp/holdout/holdout81_product_scores_final.json" \
  --out exp/holdout/e2_year_ruler.json
```
"""
from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
for _p in (HERE, BACKEND):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import ab_binding_compare as ABC  # noqa: E402
from e2_year_sim import load_resume_map, self_reported_years  # noqa: E402
from scale_recal_experiment import load_group_rows, recompute  # noqa: E402

#: **E-2 的实现形态**（三种）⇒ ⇒ 一次全跑 ⇒ **用读数定形态** ✓✓✓
#:
#: - **A 行级裁决**：年限行的**行级状态与分数**都由年限裁决给（= E-2 现在的定死口径）✓✓
#: - **B 门槛层判读**：**只改 `gate_state`**，行级状态与分数**一律不动** ✓✓
#: - **C 只挡不救**：年限**不达标**就把该行打成「简历未证明」（挡住）；**达标则维持现状**（不救）✓✓
SHAPES = ("A-行级裁决", "B-门槛层判读", "C-只挡不救")

#: 形态 A 下「年限通过时的分数口径」候选 ⇒ ⇒ 一次全跑 ⇒ 给主理人拍 ✓✓
SCORE_RULES = ("固定5", "固定3", "同组同标签中位数", "同组中位数")


def load_labels(path: str) -> Dict[str, Dict[str, Any]]:
    with open(path, "r", encoding="utf-8") as fh:
        doc = json.load(fh)
    labs = doc.get("labels") if isinstance(doc, dict) else doc
    out: Dict[str, Dict[str, Any]] = {}
    for lab in labs or []:
        name = str(lab.get("name") or "")
        if name:
            out[name] = lab
    return out


def apply_e2(rows: List[Dict[str, Any]], years: Optional[int],
             rule: str, shape: str = "A-行级裁决") -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """把 E-2 套到一组要求行上 ⇒ 返回 (新行, 改动明细) ✓✓"""
    from app.services.year_verify import parse_min_years

    #: 先算好「同组满足行的分数」，供中位数口径用 ✓✓
    same_tag_scores: Dict[str, List[int]] = defaultdict(list)
    all_scores: List[int] = []
    for r in rows:
        sc = r.get("score")
        if r.get("state") == "满足" and isinstance(sc, (int, float)):
            all_scores.append(int(sc))
            same_tag_scores[str(r.get("tag_id") or "")].append(int(sc))

    out: List[Dict[str, Any]] = []
    changes: List[Dict[str, Any]] = []
    for r in rows:
        text = str(r.get("text") or "")
        n = parse_min_years(text)
        new = dict(r)
        if n is None or str(r.get("level") or "") != "must" or years is None:
            out.append(new)
            continue
        passed = int(years) >= int(n)
        old_state = str(r.get("state") or "")
        old_score = r.get("score")
        if shape == "B-门槛层判读":
            #: **只改门槛层判读**，行级状态与分数一律不动 ✓✓
            new["gate_state"] = "通过" if passed else "不通过"
            if str(new.get("gate_state")) == str(r.get("gate_state")):
                out.append(new)
                continue
            changes.append({
                "req_code": r.get("req_code"), "要求": text, "N": n,
                "自述年限": years, "旧": [old_state, old_score, r.get("gate_state")],
                "新": [new["state"], new["score"], new["gate_state"]], "口径": shape,
            })
            out.append(new)
            continue
        if shape == "C-只挡不救":
            #: **不达标就挡住；达标维持现状**（不救）✓✓
            if passed or old_state == "简历未证明":
                out.append(new)
                continue
            new["state"] = "简历未证明"
            new["score"] = None
            changes.append({
                "req_code": r.get("req_code"), "要求": text, "N": n,
                "自述年限": years, "旧": [old_state, old_score, r.get("gate_state")],
                "新": [new["state"], new["score"], new["gate_state"]], "口径": shape,
            })
            out.append(new)
            continue
        if passed:
            if old_state == "满足":
                out.append(new)
                continue
            score = _pick_score(rule, same_tag_scores, all_scores, r)
            new["state"] = "满足"
            new["score"] = score
        else:
            if old_state == "简历未证明":
                out.append(new)
                continue
            new["state"] = "简历未证明"
            new["score"] = None
        changes.append({
            "req_code": r.get("req_code"), "要求": text, "N": n,
            "自述年限": years, "旧": [old_state, old_score], "新": [new["state"], new["score"]],
            "口径": rule,
        })
        out.append(new)
    return out, changes


def _pick_score(rule: str, same_tag: Dict[str, List[int]],
                all_scores: List[int], row: Dict[str, Any]) -> int:
    if rule == "固定5":
        return 5
    if rule == "固定3":
        return 3
    if rule == "同组同标签中位数":
        pool = same_tag.get(str(row.get("tag_id") or "")) or []
        if not pool:
            pool = all_scores
    else:  # 同组中位数
        pool = all_scores
    if not pool:
        return 3
    return int(round(statistics.median(pool)))


def main() -> int:
    ap = argparse.ArgumentParser(description="E-2 的尺子级模拟（只读）")
    ap.add_argument("--probe", action="append", required=True)
    ap.add_argument("--labels", action="append", required=True)
    ap.add_argument("--manifest", action="append", required=True)
    ap.add_argument("--freeze", action="append", default=[])
    ap.add_argument("--out", default="exp/holdout/e2_year_ruler.json")
    args = ap.parse_args()

    label_paths = _pairs(args.labels)
    manifest_paths = _pairs(args.manifest)
    manifests = {k: load_resume_map(v) for k, v in manifest_paths.items()}
    freezes = _pairs(args.freeze)

    doc: Dict[str, Any] = {
        "口径": {
            "分数口径": "定稿格（六件 · γ=0 · 现制贡献曲线）⇒ 复用 ab_binding_compare.score_rows",
            "档位线": ABC.THR, "覆盖度护栏": ABC.COVERAGE_FLOOR,
            "E-2 判读": "M ≥ N ⇒ 通过；M < N ⇒ 不通过；M 抽不到 ⇒ 保持现状",
            "实现形态": list(SHAPES),
            "形态说明": {
                "A-行级裁决": "年限行的行级状态与分数都由年限裁决给（E-2 现在的定死口径）",
                "B-门槛层判读": "只改 gate_state；行级状态与分数一律不动",
                "C-只挡不救": "年限不达标就把该行打成「简历未证明」；达标维持现状",
            },
            "分数口径候选": list(SCORE_RULES),
            "纪律": "**只读**：不写库、不改产品代码、不改尺子本身",
        },
        "各样本集": [],
    }

    for spec in args.probe:
        if "=" not in spec:
            raise SystemExit(f"--probe 格式应为「样本集名=路径」：{spec}")
        name, path = spec.split("=", 1)
        rows = load_group_rows(path)
        labs = load_labels(label_paths[name]) if name in label_paths else {}
        rmap = manifests.get(name) or {}

        base = ABC.score_rows(path)
        base_m = ABC.metrics(base, labs)

        # ---- 对账：基线臂 vs 冻结件 ✓✓ ----
        fz = freezes.get(name)
        reconcile = None
        if fz:
            with open(fz, "r", encoding="utf-8") as fh:
                frozen = json.load(fh)
            diffs = []
            for gname, fv in (frozen.get("scores") or frozen).items():
                if not isinstance(fv, dict) or gname not in base:
                    continue
                cur = base[gname].get("S")
                if cur is None or fv.get("S") is None:
                    continue
                if abs(float(cur) - float(fv["S"])) > 1e-6:
                    diffs.append({"组": gname, "冻结 S": fv.get("S"), "基线 S": cur})
            reconcile = {"比对组数": len(frozen.get("scores") or frozen), "差异组数": len(diffs),
                         "差异样例": diffs[:5]}
            if diffs:
                print(f"❌ [{name}] 基线与冻结件不一致（{len(diffs)} 组）⇒ 硬停")
                return 2
            print(f"[对账] {name}: 基线与冻结件逐位相同 ✓✓")

        variants: Dict[str, Any] = {}
        for shape, rule in [(sh, ru) for sh in SHAPES for ru in
                            (SCORE_RULES if sh == "A-行级裁决" else ("-",))]:
            new_rows = {g: [] for g in rows}
            changes_all: List[Dict[str, Any]] = []
            for gname, grows in rows.items():
                info = rmap.get(gname) or {}
                years = info.get("自述年限")
                newg, ch = apply_e2(grows, years, rule, shape)
                new_rows[gname] = newg
                for c in ch:
                    c["组"] = gname
                changes_all.extend(ch)
            scored: Dict[str, Dict[str, Any]] = {}
            for gname, grows in new_rows.items():
                s, c = recompute(grows, ABC.FINAL_SPEC)
                scored[gname] = {"S": s, "C": c, "band": ABC.band_of(s, c),
                                 "层": "A" if c >= 0.60 else ("B" if c >= 0.40 else "C")}
            m = ABC.metrics(scored, labs)
            flips = []
            for gname in sorted(set(base) | set(scored)):
                b0, b1 = base.get(gname), scored.get(gname)
                if not b0 or not b1:
                    continue
                if b0.get("band") != b1.get("band"):
                    lab = labs.get(gname) or {}
                    flips.append({
                        "组": gname, "正本档": lab.get("band"),
                        "现状档": b0.get("band"), "E-2 档": b1.get("band"),
                        "现状 S": b0.get("S"), "E-2 S": b1.get("S"),
                        "现状 C": b0.get("C"), "E-2 C": b1.get("C"),
                    })
            key = rule if shape == "A-行级裁决" else shape
            variants[key] = {"形态": shape, "分数口径": rule, "指标": m,
                             "档位翻转": flips, "改动的行": changes_all}
            all_m = m.get("全体") or {}
            print(f"[模拟·{key}] {name}: 一致率 {all_m.get('一致率')} · 假升 {all_m.get('假升')} · "
                  f"假杀 {all_m.get('假杀')} · 档位翻转 {len(flips)} 组 · 改动 {len(changes_all)} 行")

        doc["各样本集"].append({
            "样本集": name, "产物": os.path.basename(path),
            "基线": base_m, "对账": reconcile,
            "E-2 各分数口径": variants,
        })

    out = args.out if os.path.isabs(args.out) else os.path.join(BACKEND, args.out)
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=1)
    print(f"落盘：{out}")
    return 0


def _pairs(items: List[str]) -> Dict[str, str]:
    out: Dict[str, str] = {}
    for spec in items or []:
        if "=" not in spec:
            raise SystemExit(f"格式应为「名字=路径」：{spec}")
        k, v = spec.split("=", 1)
        out[k] = v
    return out


if __name__ == "__main__":
    raise SystemExit(main())
