# -*- coding: utf-8 -*-
"""留出集 · **档位线乐观上界探针**（只读）✓✓

## 它回答什么 ✓✓

护栏扫描（`exp/holdout_floor_sensitivity.py`）已经证明：
**护栏不是那把总钥匙** —— 护栏从 0.40 提到 0.70，硬判据也只从 2/7 涨到 4/7 ✓✓
⇒ 剩下的失分集中在**档位线本身**（层 A 整体一致率只有 0.357 = 28 组只对 10 组）✓✓

⇒ 于是有一个**决定性的前置问题**：

> **如果三条档位线能被拟到「最完美」，判据到底能不能过？**

* **能过** ⇒ 病根是「线没拟好」⇒ **重拟线**这条路走得通（且值得立项）✓✓
* **过不了** ⇒ 病根是「**这批分数根本表达不出人工档位**」⇒ 任何线拟合都救不了
  ⇒ 必须动**判定层/证据**（A1–A6 / γ / 护栏之外的东西）⇒ **别把力气花在重拟线上** ✓✓

## ⚠️ 这个「上界」怎么读（**重要**）✓✓

探针在**留出集自己的标签上**搜最优线 ⇒ 它是**样本内乐观上界**，
**不是**「拟出来的线能用」的证据 ⇒

* 它只回答「**可能性**」，不回答「**可推广性**」✓✓
* 要真上线，线必须在**别的样本**上拟（50 组锚定集 / 未来的真人留出集）⇒ **走主理人签字** ✓✓
* 默认标签是**代理标注**批次 ⇒ 结论是「以代理标签为准」⇒ **真人标签回来后必须重跑** ✓✓

## 口径纪律 ✓✓

* **判据阈值一个字没动**（用 `exp/holdout_eval.py::CRITERIA` 那几条）✓✓
* **只读**：不写库、不改产品代码、不碰任何冻结件、不改 `app/` ✓✓
* **不产生可直接上线的线** ⇒ 产物里带「⛔ 不可直接上线」的显式标注 ✓✓

## 用法 ✓✓

```bash
cd backend
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/holdout_bandline_oracle.py \
  --labels exp/labels/holdout81_llmproxy.json \
  --freeze-file exp/holdout/holdout81_product_scores_final.json \
  --out exp/holdout/holdout81_bandline_oracle.json
```
"""

import argparse
import io
import json
import os
import sys
from itertools import combinations
from typing import Any, Dict, List, Optional, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
sys.path.insert(0, HERE)

import holdout_eval as H  # noqa: E402

BAND_LEVEL = {"优秀": 3, "良好": 2, "一般": 1, "不匹配": 0}


def _band_by_score(score: float, thr: Dict[str, float]) -> str:
    for name in ("优秀", "良好", "一般"):
        if score >= thr.get(name, float("inf")):
            return name
    return "不匹配"


def _metrics(prod: Dict[str, Any], labels: Dict[str, Any], thr: Dict[str, float],
             floor: float) -> Dict[str, Any]:
    """给定三条线 + 护栏 ⇒ 算那 7 条硬判据 + 关键读数 ✓✓"""
    names = list(prod)
    p_band, p_score = {}, {}
    for n in names:
        c, s = prod[n].get("定稿覆盖度"), prod[n].get("定稿分")
        if c is None or s is None:
            continue
        p_score[n] = s
        p_band[n] = _band_by_score(s, thr) if c >= floor else "不匹配"

    def layer_of(n: str) -> str:
        c = prod[n].get("定稿覆盖度") or 0
        return "A" if c >= 0.60 else ("B" if c >= 0.40 else "C")

    lab_band = {n: labels[n]["band"] for n in names if n in labels}
    lab_lvl = {n: BAND_LEVEL[lab_band[n]] for n in lab_band}
    sub = lambda lay: [(n, p_score[n], lab_lvl[n]) for n in names
                       if layer_of(n) == lay and n in lab_band and n in p_score]
    rate = lambda items: (round(sum(1 for n, _, _ in items
                                     if p_band[n] == lab_band[n]) / len(items), 4)
                          if items else None)

    a, b = sub("A"), sub("B")
    re_a = H._reordering([s for _, s, _ in a], [l for _, _, l in a])
    b_nm = [n for n, _, _ in b if lab_band[n] == "不匹配"]
    b_recall = (round(sum(1 for n in b_nm if p_band[n] == "不匹配") / len(b_nm), 4)
                if b_nm else None)
    b_up = [n for n in b_nm if p_band[n] != "不匹配"]
    all_nm = [n for n in names if n in lab_band and lab_band[n] == "不匹配"]
    all_recall = (round(sum(1 for n in all_nm if p_band.get(n) == "不匹配")
                         / len(all_nm), 4) if all_nm else None)
    nonfb = [(n, p_score[n], lab_lvl[n]) for n in names
             if n in lab_band and lab_band[n] != "不匹配" and n in p_score]
    scored = [(n, p_score[n], lab_lvl[n]) for n in names
              if n in lab_band and n in p_score]

    m = {
        "层A_整体一致率": rate(a),
        "层A_重排一致率": re_a["重排一致率"],
        "层B_不匹配召回": b_recall,
        "层B_误升档数": len(b_up),
        "汇总一致率": rate(scored),
        "非兜底子集一致率": rate(nonfb),
        "全体_不匹配召回": all_recall,
        "出分组数": sum(1 for n in names if p_band.get(n, "不匹配") != "不匹配"),
        "档位分布": {b: sum(1 for n in names if p_band.get(n) == b)
                    for b in ("优秀", "良好", "一般", "不匹配")},
    }
    m["过判据数"] = (
        (1 if (m["层A_整体一致率"] or 0) >= 0.75 else 0)
        + (1 if (m["层A_重排一致率"] or 0) >= 0.70 else 0)
        + (1 if (m["层B_不匹配召回"] or 0) >= 0.70 else 0)
        + (1 if m["层B_误升档数"] == 0 else 0)
        + (1 if (m["汇总一致率"] or 0) >= 0.75 else 0)
        + (1 if (m["非兜底子集一致率"] or 0) >= 0.70 else 0)
        + (1 if (m["全体_不匹配召回"] or 0) >= 0.70 else 0)
    )
    return m


def oracle(prod: Dict[str, Any], labels: Dict[str, Any], floor: float,
           max_cand: int = 200) -> Dict[str, Any]:
    """**穷举三条线** ⇒ 找「样本内最优」✓✓ —— 只能当**上界**读 ⚠️"""
    scores = sorted({round(prod[n]["定稿分"], 6) for n in prod
                     if prod[n].get("定稿分") is not None
                     and (prod[n].get("定稿覆盖度") or 0) >= floor}, reverse=True)
    if len(scores) > max_cand:      # 太多 ⇒ 均匀抽稀（保持量纲）⚠️
        step = len(scores) / float(max_cand)
        scores = [scores[int(i * step)] for i in range(max_cand)]
    # ⇒ 候选：**优先严格递减**（优秀 > 良好 > 一般）✓✓
    # ⇒ 只有在**候选不足 3 个**的退化情形下才放宽成非严格（否则一条候选都没有 ⇒ 探针空转）✓✓
    strict = [c for c in combinations(scores, 3) if c[0] > c[1] > c[2]]
    if strict:
        cands = strict
    else:
        from itertools import combinations_with_replacement
        cands = [c for c in combinations_with_replacement(sorted(scores), 3)
                 if c[0] >= c[1] >= c[2]]
    best: Optional[Tuple[Tuple[int, float, float], Dict[str, float], Dict[str, Any]]] = None
    tried = 0
    for hi, mid, lo in cands:
        thr = {"优秀": hi, "良好": mid, "一般": lo, "不匹配": 0.0}
        m = _metrics(prod, labels, thr, floor)
        tried += 1
        key = (m["过判据数"], m["层A_整体一致率"] or 0,
               m["非兜底子集一致率"] or 0)
        if best is None or key > best[0]:
            best = (key, thr, m)
    assert best is not None
    return {"最优线": best[1], "最优读数": best[2], "枚举组合数": tried,
            "护栏": floor}


def main() -> int:
    ap = argparse.ArgumentParser(description="留出集 · 档位线乐观上界探针（只读）")
    ap.add_argument("--labels", default=os.path.join(
        HERE, "labels", "holdout81_llmproxy.json"))
    ap.add_argument("--freeze-file", default=os.path.join(
        HERE, "holdout", "holdout81_product_scores_final.json"))
    ap.add_argument("--floors", default="0.40,0.50,0.60")
    ap.add_argument("--out", default=os.path.join(
        HERE, "holdout", "holdout81_bandline_oracle.json"))
    args = ap.parse_args()

    if not os.path.exists(args.labels):
        print(f"!! 人工正本不存在：{args.labels}")
        return 2
    frozen = H._read(args.freeze_file)
    labels = H.load_labels(args.labels)
    prod = {r["name"]: r for r in frozen["产品侧"]}
    cur_thr = frozen["定稿格"]["档位线"]

    out = {
        "说明": "留出集 · 档位线**乐观上界**探针（只读）",
        "⚠️怎么读": "**样本内乐观上界**，只回答「可能性」，**不回答「可推广性」** ⇒ "
                    "⛔ **产出的线不可直接上线**（要上线必须走主理人签字 + 换样本拟）✓✓",
        "标签来源": os.path.basename(args.labels),
        "⚠️标签性质": "**代理标注**（ChatGPT + 豆包代理）⇒ 结论以代理标签为准 ⇒ 真人标签回来后必须重跑",
        "现行定稿线": cur_thr,
        "各护栏": {},
    }

    print("档位线乐观上界探针（⛔ 样本内上界，线不可直接上线）✓✓")
    hdr = (f"{'护栏':>5} {'过判据':>6} {'层A一致':>8} {'层A重排':>8} {'层B召回':>8} "
           f"{'层B误升':>8} {'汇总':>7} {'非兜底':>7} {'全体召回':>8}  最优线")
    print(hdr)
    print("-" * len(hdr))
    for f in [float(x) for x in args.floors.split(",") if x.strip()]:
        r = oracle(prod, labels, f)
        out["各护栏"][f"{f:.2f}"] = r
        m = r["最优读数"]
        thr = r["最优线"]
        print(f"{f:>5.2f} {m['过判据数']:>4}/7 {str(m['层A_整体一致率']):>8} "
              f"{str(m['层A_重排一致率']):>8} {str(m['层B_不匹配召回']):>8} "
              f"{m['层B_误升档数']:>8} {str(m['汇总一致率']):>7} "
              f"{str(m['非兜底子集一致率']):>7} {str(m['全体_不匹配召回']):>8}  "
              f"优{thr['优秀']:.1f}/良{thr['良好']:.1f}/一{thr['一般']:.1f}")

    # 与现行线在同一护栏下对比 ⇒ 「重拟线到底值不值」✓✓
    print("\n【对照】现行定稿线（同护栏）：")
    for f in [float(x) for x in args.floors.split(",") if x.strip()]:
        m = _metrics(prod, labels, cur_thr, f)
        print(f"{f:>5.2f} {m['过判据数']:>4}/7 {str(m['层A_整体一致率']):>8} "
              f"{str(m['层A_重排一致率']):>8} {str(m['层B_不匹配召回']):>8} "
              f"{m['层B_误升档数']:>8} {str(m['汇总一致率']):>7} "
              f"{str(m['非兜底子集一致率']):>7} {str(m['全体_不匹配召回']):>8}  "
              f"优{cur_thr['优秀']:.1f}/良{cur_thr['良好']:.1f}/一{cur_thr['一般']:.1f}")
    out["现行线读数"] = {
        f"{f:.2f}": _metrics(prod, labels, cur_thr, f)
        for f in [float(x) for x in args.floors.split(",") if x.strip()]
    }

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with io.open(args.out, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)
    print(f"\n落盘：{args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
