# -*- coding: utf-8 -*-
"""**判据 V2 的「固定 population」名单落盘器**（只读）✓✓

## 它是什么 ✓✓

判据 V2（`docs/V3.2-判定层改造-判据V2条文草案-v0.md`）的第一条：
**层的划分以「基线臂」为准、划一次、锁死 ⇒ ⇒ 成员名单必须落盘成文件 ⇒ ⇒ 可复现、可核对** ✓✓

⇒ ⇒ 本脚本就是**把那份名单算出来并落盘**的（**只读**：不碰任何判定逻辑）✓✓

## 层规则（**必须与判据同款**）✓✓

`A` = 覆盖度 ≥ 0.60 · `B` = 覆盖度 ≥ 0.40 · `C` = 其余 ✓✓
⇒ ⇒ **复用 `exp/ab_binding_criteria.py::layer_of`** ⇒ ⇒ **不许另写一份**（漂移风险）✓✓

## 两种输入源 ✓✓

* `--scores`：冻结件（`exp/holdout/holdout81_product_scores_final.json`）⇒ **已提交的基线产品分** ✓✓
* `--reqs`：离线探针产物（`aijm_caliber_reqs.json`）⇒ ⇒ **用判据同款 `score_rows` 重算** ✓✓

⇒ ⇒ **两个源算出的层成员必须一致** ⇒ ⇒ 不一致 ⇒ **硬停**（说明尺子漂了）✓✓⚠️

## 用法 ✓✓

```bash
cd backend
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/criteria_v2_population.py \
    --scores exp/holdout/holdout81_product_scores_final.json \
    --out exp/holdout/criteria_v2_population.json
```
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any, Dict, List, Optional

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
for _p in (HERE, BACKEND):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from ab_binding_criteria import band_of, fixed_population, layer_of  # noqa: E402  ⇒ ⇒ **层规则不许另写一份** ✓✓

#: 层 → 阈值说明（落盘用）✓✓
LAYER_DOC = {
    "A": "覆盖度 ≥ 0.60",
    "B": "0.40 ≤ 覆盖度 < 0.60",
    "C": "覆盖度 < 0.40",
}


def _abs(p: str) -> str:
    return p if os.path.isabs(p) else os.path.join(BACKEND, p)


def from_scores(path: str) -> Dict[str, Dict[str, Any]]:
    """**从冻结件读基线覆盖度**（产品侧冻结件已带「层」字段）✓✓"""
    with open(_abs(path), "r", encoding="utf-8") as fh:
        doc = json.load(fh)
    rows = doc.get("产品侧") or []
    out: Dict[str, Dict[str, Any]] = {}
    for r in rows:
        name = r.get("name")
        cov = r.get("定稿覆盖度")
        if not name or cov is None:
            continue
        s = r.get("定稿分")
        out[name] = {
            "覆盖度": cov,
            "层": layer_of(float(cov)),
            #: ⚠️ **对外档 = 带护栏 0.40** ⇒ 用 `band_of` 重算 ⇒ ⇒
            #: 冻结件里的「定稿档」是**矩阵档（不带护栏）** ⇒ ⇒ **两套不可混用** ✓✓
            "档": band_of(s, float(cov)),
            "矩阵档(冻结件)": r.get("定稿档(定稿线)"),
            "分数": s,
            "冻结件层字段": r.get("层"),
        }
    return out


def from_reqs(path: str) -> Dict[str, Dict[str, Any]]:
    """**从探针产物重算**（判据同款 `score_rows`）✓✓"""
    from ab_binding_criteria import score_rows
    scored = score_rows(_abs(path))
    out: Dict[str, Dict[str, Any]] = {}
    for name, sc in scored.items():
        cov = sc.get("C")
        if cov is None:
            continue
        out[name] = {
            "覆盖度": cov,
            "层": layer_of(float(cov)),
            "档": sc.get("band"),
            "矩阵档(冻结件)": None,
            "分数": sc.get("S"),
            "冻结件层字段": None,
        }
    return out


def baseline_readings(rows: Dict[str, Dict[str, Any]],
                      labels_path: str) -> Dict[str, Any]:
    """**基线的固定 population 读数**（用判据同款 `fixed_population`）✓✓

    ⇒ ⇒ **基线对基线** ⇒ ⇒ 读数就是「基线臂的层内错档结构」⇒ ⇒
    ⇒ ⇒ **把它落进名单文件 ⇒ ⇒ 尺子漂了立刻看得见**（守卫钉住它）✓✓✓
    """
    with open(_abs(labels_path), "r", encoding="utf-8") as fh:
        lab = json.load(fh)
    labels = {r["name"]: r for r in (lab.get("labels") if isinstance(lab, dict) and "labels" in lab else lab)}
    off = {n: {"S": r["分数"], "C": r["覆盖度"], "band": r["档"], "层": r["层"]}
           for n, r in rows.items()}
    fp = fixed_population(off, off, labels)
    return {lay: {"组数": fp[f"层{lay}"]["组数"],
                  **fp[f"层{lay}"]["基线"]}
            for lay in ("A", "B", "C")}


def build(sources: List[tuple]) -> Dict[str, Any]:
    """**把各源的名单合成一份** ⇒ ⇒ 两个源不一致 ⇒ **硬停** ✓✓⚠️"""
    per_source: Dict[str, Dict[str, Dict[str, Any]]] = {}
    for tag, fn, path in sources:
        per_source[tag] = fn(path)

    #: 层成员名单（按第一个源）✓✓
    base_tag, base = next(iter(per_source.items()))
    roster: Dict[str, List[str]] = {"A": [], "B": [], "C": []}
    detail: Dict[str, Any] = {}
    for name in sorted(base):
        lay = base[name]["层"]
        roster[lay].append(name)
        detail[name] = base[name]

    #: 交叉核对：各源的层成员必须逐位相同 ✓✓
    checks: List[Dict[str, Any]] = []
    for tag, rows in per_source.items():
        if tag == base_tag:
            continue
        #: ⚠️ **两个源的组集可能不一样**（例：126 组 vs 81 组）⇒ ⇒
        #: ⇒ **只在交集上核对**；**只在某一源里有的组**单独列出来（不判漂）✓✓
        common = sorted(set(base) & set(rows))
        only_base = sorted(set(base) - set(rows))
        only_other = sorted(set(rows) - set(base))
        other = {lay: [n for n in common if rows[n]["层"] == lay]
                 for lay in ("A", "B", "C")}
        mine = {lay: [n for n in common if base[n]["层"] == lay]
                for lay in ("A", "B", "C")}
        same = all(other[lay] == mine[lay] for lay in ("A", "B", "C"))
        checks.append({"源": tag, "交集组数": len(common),
                       "层成员与基线源一致": same,
                       "各层组数(交集)": {lay: len(other[lay]) for lay in ("A", "B", "C")},
                       "只在基线源": only_base, "只在该源": only_other})
        if not same:
            diff = {lay: {"基线": mine[lay], "该源": other[lay]}
                    for lay in ("A", "B", "C") if other[lay] != mine[lay]}
            raise SystemExit(f"❌ 源之间层成员不一致 ⇒ 尺子漂了 ⇒ 停下：{json.dumps(diff, ensure_ascii=False)[:600]}")

    #: 冻结件自带的「层」字段也要核对（防的是「规则改了但名单没重锁」）✓✓
    mism = [n for n, d in detail.items()
            if d.get("冻结件层字段") and not str(d["冻结件层字段"]).startswith(d["层"])]
    if mism:
        raise SystemExit(f"❌ 冻结件的层字段与规则算出来的不一致：{mism[:8]} ⇒ 停下")

    return {
        "说明": "**判据 V2 的固定 population 名单**（层划分锁死在基线臂 ⇒ 分母固定 ⇒ "
                "读数只回答「有没有制造新的错误」）✓✓",
        "基线臂": "本轮要评估的那一刀**全部旗关掉**的状态",
        "层规则": LAYER_DOC,
        "层成员名单": roster,
        "各层组数": {lay: len(roster[lay]) for lay in ("A", "B", "C")},
        "组明细": detail,
        "交叉核对": checks,
        "纪律": "**换样本集时必须重锁一次，且必须在用新样本出读数之前锁** ⇒ 记进变更记录 ✓✓",
    }


def attach_baseline(doc: Dict[str, Any], rows: Dict[str, Dict[str, Any]],
                    labels_path: str) -> Dict[str, Any]:
    """**把基线的固定 population 读数钉进文件** ⇒ ⇒ 尺子漂了立刻看得见 ✓✓✓"""
    doc["基线固定population读数"] = baseline_readings(rows, labels_path)
    doc["基线读数说明"] = ("基线对基线 ⇒ 就是「基线臂的层内错档结构」⇒ "
                           "守卫钉住它 ⇒ **尺子漂了立刻红** ✓✓✓")
    #: ⚠️ **没有正本的组不参与读数** ⇒ ⇒ 必须**显式标出来**（空口径不许装作测到了）✓✓
    with open(_abs(labels_path), "r", encoding="utf-8") as fh:
        lab = json.load(fh)
    labeled = {r["name"] for r in (lab.get("labels") if isinstance(lab, dict)
                                   and "labels" in lab else lab)}
    unlabeled = sorted(set(rows) - labeled)
    doc["没有正本因而没测到的组"] = unlabeled
    if unlabeled:
        doc["没测到说明"] = (f"**{len(unlabeled)} 组没有盲标正本 ⇒ 不参与层内读数 ⇒ "
                             f"这些组是「没测到」，不是「过了」** ⇒ ⇒ "
                             f"扩样标注回来后要重算 ✓✓")
    return doc


def main() -> int:
    ap = argparse.ArgumentParser(description="判据 V2 固定 population 名单落盘器（只读）")
    ap.add_argument("--scores", default="", help="冻结件产品分 JSON")
    ap.add_argument("--reqs", default="", help="离线探针产物（aijm_caliber_reqs.json）")
    ap.add_argument("--base", default="", choices=["", "scores", "reqs"],
                    help="基线源（名单的主来源）：scores=冻结件 · reqs=探针产物 ⇒ "
                         "**换样本集重锁时必须指到新样本集的那一份** ✓✓")
    ap.add_argument("--labels", default="exp/labels/holdout81_blind.json",
                    help="盲标正本（用来算基线的层内读数）")
    ap.add_argument("--out", default="exp/holdout/criteria_v2_population.json")
    args = ap.parse_args()

    sources: List[tuple] = []
    if args.scores:
        sources.append(("冻结件", from_scores, args.scores))
    if args.reqs:
        sources.append(("探针", from_reqs, args.reqs))
    if not sources:
        raise SystemExit("至少给 --scores 或 --reqs 其中一个")
    #: ⇒ **基线源 = 这份名单的主来源**（其余源只做交叉核对）⚠️
    #: ⚠️ **换样本集重锁时，基线源必须换成新样本集的那一份** ⇒ ⇒ **不能只靠参数顺序** ✓✓
    if args.base:
        want = {"scores": "冻结件", "reqs": "探针"}[args.base]
        sources.sort(key=lambda x: 0 if x[0] == want else 1)

    doc = build(sources)
    if args.labels:
        base_rows = next(iter(sources))[1](next(iter(sources))[2])
        doc = attach_baseline(doc, base_rows, args.labels)
    out = _abs(args.out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=1)
    print(f"[population] 各层组数：{doc['各层组数']} ⇒ 落盘 {args.out}")
    for c in doc["交叉核对"]:
        print(f"  交叉核对 {c['源']}：交集 {c.get('交集组数', '-')} 组 · "
              f"一致={c['层成员与基线源一致']} · {c.get('各层组数(交集)', c.get('各层组数'))}")
    if "基线固定population读数" in doc:
        for lay, rec in doc["基线固定population读数"].items():
            print(f"  基线 层{lay}：组数 {rec['组数']} · "
                  f"一致 {rec['一致']} · 假升 {rec['假升']} · 假杀 {rec['假杀']} · "
                  f"误升档 {rec['误升档']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
