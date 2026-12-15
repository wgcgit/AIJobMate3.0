# -*- coding: utf-8 -*-
"""抽证绑定 · **A/B 实跑对比**（只读）✓✓

## 它回答什么 ✓✓

「把某条绑定加进判定层，到底治好了什么、又弄坏了什么」⇒ **必须实跑**（行级模拟不够）✓✓

⇒ 两条臂（同一套代码，只差 `JUDGE_SEMANTIC_BINDING` 旗）⇒
⇒ **留出集 81 组**（盲标正本标签）⇒ 层 A/B/C 一致率 · 假升 · 假杀 · 层内重排 ✓✓
⇒ **锚定集 50 组**（真人标签）⇒ 一致率 · 假升 · 假杀（**真伤**）✓✓
⇒ ⇒ **判据阈值不动 · 档位线不动 · 护栏不动** ✓✓

## 口径纪律 ✓✓

* **先对账**：基线臂必须与冻结件**逐位相同**（S/C 差 > 1e-6 ⇒ 硬停）⇒ 否则两臂不是同一格口径 ✓✓
* **只读**：不写库、不改产品代码、不改标签、不改判据 ✓✓
* **真伤必须报**：人工高档被降档 = 真伤 ⇒ 不许只报好看的那半边 ✓✓

## 用法 ✓✓

```bash
cd backend
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/ab_binding_compare.py \
  --holdout-off "<绝对路径>/off_holdout/aijm_caliber_reqs.json" \
  --holdout-on  "<绝对路径>/on_holdout/aijm_caliber_reqs.json" \
  --anchor-off  "<绝对路径>/off_anchor/aijm_caliber_reqs.json" \
  --anchor-on   "<绝对路径>/on_anchor/aijm_caliber_reqs.json" \
  --holdout-labels exp/labels/holdout81_blind.json \
  --anchor-labels exp/labels/anchor50_human.json \
  --freeze-file exp/holdout/holdout81_product_scores_final.json \
  --out exp/holdout/ab_binding_compare.json
```
"""

from __future__ import annotations

import argparse
import io
import json
import os
import sys
from collections import defaultdict
from typing import Any, Dict, List, Optional, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, BACKEND)

import holdout_eval as H  # noqa: E402
from scale_recal_experiment import load_group_rows, recompute  # noqa: E402

BAND_LEVEL = {"优秀": 3, "良好": 2, "一般": 1, "不匹配": 0}

#: **定稿格**（六件 · γ=0 · 现制贡献曲线）✓✓
FINAL_SPEC = {
    "name": "定稿格（六件 · γ=0 · 现制贡献曲线）",
    "k1": 1.0, "k2": 1.0, "wmode": "linear",
    "c4": 0.75, "c3": 0.50, "c2": 0.25, "c1": 0.00,
    "s1_excl": False, "gamma": 0.0,
}

#: **定稿档位线**（`app/core/band_lines.py::PAIRED_BAND_LINES['coverage_product']`）✓✓
THR = {"优秀": 35.818182, "良好": 26.520637, "一般": 9.029742, "不匹配": 0.0}
COVERAGE_FLOOR = 0.40


def band_of(s: Optional[float], c: float) -> str:
    if s is None or c < COVERAGE_FLOOR:
        return "不匹配"
    if s >= THR["优秀"]:
        return "优秀"
    if s >= THR["良好"]:
        return "良好"
    if s >= THR["一般"]:
        return "一般"
    return "不匹配"


def score_rows(reqs_path: str) -> Dict[str, Dict[str, Any]]:
    groups = load_group_rows(reqs_path)
    out: Dict[str, Dict[str, Any]] = {}
    for name, rows in groups.items():
        s, c = recompute(rows, FINAL_SPEC)
        out[name] = {"S": s, "C": c, "band": band_of(s, c),
                     "层": "A" if c >= 0.60 else ("B" if c >= 0.40 else "C")}
    return out


def layer_of(c: float) -> str:
    return "A" if c >= 0.60 else ("B" if c >= 0.40 else "C")


def metrics(scored: Dict[str, Dict[str, Any]],
            labels: Dict[str, Any]) -> Dict[str, Any]:
    per: Dict[str, Dict[str, Any]] = defaultdict(
        lambda: {"组数": 0, "一致": 0, "假升": 0, "假杀": 0, "档位": {}})
    tot = {"组数": 0, "一致": 0, "假升": 0, "假杀": 0}
    for name, sc in scored.items():
        lab = labels.get(name)
        if not lab or not lab.get("band"):
            continue
        hb, pb = lab["band"], sc["band"]
        lay = layer_of(sc["C"])
        d = BAND_LEVEL[pb] - BAND_LEVEL[hb]
        for m in (per[lay], tot):
            m["组数"] += 1
            if d == 0:
                m["一致"] += 1
            elif d > 0:
                m["假升"] += 1
            else:
                m["假杀"] += 1
        per[lay]["档位"][name] = pb
    for m in list(per.values()) + [tot]:
        m["一致率"] = round(m["一致"] / m["组数"], 4) if m["组数"] else None
    # 层 A 重排（主判定）✓✓
    a_names = [n for n in scored if layer_of(scored[n]["C"]) == "A"
               and n in labels and labels[n].get("band")
               and scored[n]["S"] is not None]
    reo = H._reordering([scored[n]["S"] for n in a_names],
                        [BAND_LEVEL[labels[n]["band"]] for n in a_names]) if len(a_names) >= 2 else {}
    # 非兜底（人工档 ≠ 不匹配）一致率 ✓✓
    nm = [(n, scored[n]["S"]) for n in scored
          if n in labels and labels[n].get("band") and labels[n]["band"] != "不匹配"
          and scored[n]["S"] is not None]
    nm_hits = sum(1 for n, s in nm if band_of(s, scored[n]["C"]) == labels[n]["band"])
    # 全体不匹配召回（人工=不匹配 ⇒ 产品=不匹配）✓✓
    mm = [(n, scored[n]["S"]) for n in scored
          if n in labels and labels[n].get("band") == "不匹配" and scored[n]["S"] is not None]
    mm_hits = sum(1 for n, s in mm if band_of(s, scored[n]["C"]) == "不匹配")
    return {
        "分层": {k: v for k, v in per.items()},
        "全体": tot,
        "层A_重排": reo,
        "非兜底一致率": round(nm_hits / len(nm), 4) if nm else None,
        "非兜底组数": len(nm),
        "不匹配召回": round(mm_hits / len(mm), 4) if mm else None,
        "不匹配组数": len(mm),
        "出分组数": sum(1 for n in scored if scored[n]["S"] is not None),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="抽证绑定 A/B 实跑对比（只读）")
    ap.add_argument("--holdout-off", required=True)
    ap.add_argument("--holdout-on", required=True)
    ap.add_argument("--anchor-off", required=True)
    ap.add_argument("--anchor-on", required=True)
    ap.add_argument("--holdout-labels", default="exp/labels/holdout81_blind.json")
    ap.add_argument("--anchor-labels", default="exp/labels/anchor50_human.json")
    ap.add_argument("--freeze-file", default="exp/holdout/holdout81_product_scores_final.json")
    ap.add_argument("--out", default="exp/holdout/ab_binding_compare.json")
    args = ap.parse_args()

    hold_lab = H.load_labels(args.holdout_labels)
    anc_lab = H.load_labels(args.anchor_labels)
    frozen = json.load(io.open(args.freeze_file, encoding="utf-8"))
    prod = {r["name"]: r for r in frozen["产品侧"]}

    h_off = score_rows(args.holdout_off)
    h_on = score_rows(args.holdout_on)
    a_off = score_rows(args.anchor_off)
    a_on = score_rows(args.anchor_on)

    # ---- ① 对账：留出集基线臂必须与冻结件逐位相同 ✓✓
    bad = []
    for name, sc in h_off.items():
        f = prod.get(name)
        if not f:
            continue
        if abs((sc["S"] or 0) - (f.get("定稿分") or 0)) > 1e-6 or \
           abs(sc["C"] - (f.get("定稿覆盖度") or 0)) > 1e-6:
            bad.append(f"{name}: S={sc['S']:.6f}/C={sc['C']:.6f} vs 冻结 "
                       f"S={f.get('定稿分')}/C={f.get('定稿覆盖度')}")
    if bad:
        raise SystemExit("!! 对账失败 ⇒ 基线臂与冻结件不是同一格口径 ⇒ 硬停：\n   "
                         + "\n   ".join(bad[:10]))
    print(f"[对账] 留出集基线臂与冻结件逐位相同（{len(h_off)} 组）✓✓")

    def report(tag: str, off: Dict[str, Any], on: Dict[str, Any]) -> Dict[str, Any]:
        print(f"\n=== {tag} ===")
        print(f"{'指标':<22}{'基线':>12}{'x1 开':>12}")
        keys = [("全体·一致率", ("全体", "一致率")), ("全体·假升", ("全体", "假升")),
                ("全体·假杀", ("全体", "假杀")), ("出分组数", None)]
        for name, path in keys:
            if path is None:
                vo, vn = off["出分组数"], on["出分组数"]
            else:
                vo, vn = off[path[0]][path[1]], on[path[0]][path[1]]
            mark = ""
            if isinstance(vo, (int, float)) and isinstance(vn, (int, float)):
                if path and path[1] == "一致率":
                    mark = " ✅" if (vn > vo) else (" ⚠️" if vn < vo else "")
                elif path and path[1] == "假升":
                    mark = " ✅" if (vn < vo) else (" ⚠️" if vn > vo else "")
                elif path and path[1] == "假杀":
                    mark = " ⚠️" if (vn > vo) else (" ✅" if vn < vo else "")
            print(f"{name:<22}{vo!s:>12}{vn!s:>12}{mark}")
        for lay in ("A", "B", "C"):
            o = off["分层"].get(lay, {}); n = on["分层"].get(lay, {})
            print(f"层{lay} 一致率/假升/假杀     "
                  f"{o.get('一致率')}/{o.get('假升')}/{o.get('假杀')}   →   "
                  f"{n.get('一致率')}/{n.get('假升')}/{n.get('假杀')}  （{o.get('组数')} 组）")
        print(f"层A 重排一致率           {off['层A_重排'].get('重排一致率')}   →   "
              f"{on['层A_重排'].get('重排一致率')}  （可比对 {on['层A_重排'].get('可比对数')}）")
        print(f"非兜底一致率              {off['非兜底一致率']}   →   {on['非兜底一致率']}"
              f"  （{off['非兜底组数']} 组）")
        print(f"不匹配召回                {off['不匹配召回']}   →   {on['不匹配召回']}"
              f"  （{off['不匹配组数']} 组）")
        return {}

    h_off_m = metrics(h_off, hold_lab)
    h_on_m = metrics(h_on, hold_lab)
    a_off_m = metrics(a_off, anc_lab)
    a_on_m = metrics(a_on, anc_lab)
    report("留出集 81 组（盲标正本 · 层A/B/C 按各臂覆盖度）", h_off_m, h_on_m)
    report("锚定集 50 组（真人标签）", a_off_m, a_on_m)

    # ---- ② 逐组翻转（谁变了、变好了还是变坏了）✓✓
    def flips(off: Dict[str, Any], on: Dict[str, Any], labels: Dict[str, Any]) -> Dict[str, Any]:
        good = bad_ = same = 0
        rows = []
        for name in off:
            if name not in on:
                continue
            ob, nb = off[name]["band"], on[name]["band"]
            if ob == nb:
                same += 1
                continue
            hb = (labels.get(name) or {}).get("band")
            if not hb:
                continue
            d_old = BAND_LEVEL[ob] - BAND_LEVEL[hb]
            d_new = BAND_LEVEL[nb] - BAND_LEVEL[hb]
            verdict = "修好" if abs(d_new) < abs(d_old) else (
                "弄坏" if abs(d_new) > abs(d_old) else "换档不改错")
            if verdict == "修好":
                good += 1
            elif verdict == "弄坏":
                bad_ += 1
            rows.append({"组": name, "基线档": ob, "x1档": nb, "人工档": hb,
                         "基线覆盖": round(off[name]["C"], 4), "新覆盖": round(on[name]["C"], 4),
                         "基线分": round(off[name]["S"] or 0, 3), "新分": round(on[name]["S"] or 0, 3),
                         "判定": verdict})
        rows.sort(key=lambda r: (r["判定"] != "修好", r["组"]))
        return {"修好": good, "弄坏": bad_, "换档不改错": len(rows) - good - bad_,
                "未变": same, "逐组": rows}

    h_flips = flips(h_off, h_on, hold_lab)
    a_flips = flips(a_off, a_on, anc_lab)
    print(f"\n[留出集] 档位翻转：修好 {h_flips['修好']} · 弄坏 {h_flips['弄坏']} · "
          f"换档不改错 {h_flips['换档不改错']}")
    for r in h_flips["逐组"]:
        print(f"   {r['组']}：{r['基线档']}→{r['x1档']}（人工 {r['人工档']}）{r['判定']}"
              f"  覆 {r['基线覆盖']}→{r['新覆盖']}")
    print(f"\n[锚定集] 档位翻转：修好 {a_flips['修好']} · 弄坏 {a_flips['弄坏']} · "
          f"换档不改错 {a_flips['换档不改错']}")
    for r in a_flips["逐组"]:
        print(f"   {r['组']}：{r['基线档']}→{r['x1档']}（人工 {r['人工档']}）{r['判定']}"
              f"  覆 {r['基线覆盖']}→{r['新覆盖']}")

    out = {
        "口径": {"定稿格": FINAL_SPEC, "档位线": THR, "覆盖度护栏": COVERAGE_FLOOR,
                 "留出集标签": args.holdout_labels, "锚定集标签": args.anchor_labels},
        "留出集": {"基线": h_off_m, "x1": h_on_m, "翻转": h_flips},
        "锚定集": {"基线": a_off_m, "x1": a_on_m, "翻转": a_flips},
    }
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with io.open(args.out, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)
    print(f"\n落盘：{args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
