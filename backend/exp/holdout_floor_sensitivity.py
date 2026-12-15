# -*- coding: utf-8 -*-
"""留出集 · **覆盖度护栏线**敏感性分析（只读）✓✓

## 它回答什么 ✓✓

81 组留出集（**代理标注**批次）跑完 ⇒ **总判定不通过**，被打掉的硬判据是：

* 层 B「不匹配」召回 = **0.0**（门槛 0.70）✗
* 层 B 误升档 = **9**（门槛 = 0）✗
* 层 A 整体一致率 = 0.357（门槛 0.75）✗

⇒ 症状指向**一个旋钮**：**覆盖度护栏（0.40）放进来多少组** ⇒
护栏越低 ⇒ 越多低覆盖组出分 ⇒ 越容易被判「过度升档」✓✓

⇒ 本脚本**只读地扫一遍护栏线**：护栏 X 下，
层 A 重排一致率 / 层 A 整体一致率 / 层 B 不匹配召回 / 层 B 误升档 /
汇总一致率 / 非兜底一致率 / 出分组数 **各是多少** ⇒
回答「**护栏画在哪，能同时保住层 A 的排序能力与层 B 的不匹配边界**」✓✓

## 口径纪律 ✓✓

* **判据阈值一个字没动** —— 这里只扫**产品侧护栏**，判据仍用
  `exp/holdout_eval.py::CRITERIA` 里那 11 条 ✓✓
* **不写库、不改产品代码、不碰任何冻结件** ✓✓
* ⚠️ **标签来源决定了结论的性质**：默认用**代理标注**批次
  （ChatGPT + 豆包代理）⇒ 结论是「**以代理标签为准**的敏感性分析」
  ⇒ **真人标签回来后必须重跑一遍** ✓✓
* ⚠️ 护栏线是**产品侧口径** ⇒ 真要改 ⇒ **走主理人签字**（本脚本只给数）✓✓

## 用法 ✓✓

```bash
cd backend
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/holdout_floor_sensitivity.py \
  --labels exp/labels/holdout81_llmproxy.json \
  --freeze-file exp/holdout/holdout81_product_scores_final.json \
  --out exp/holdout/holdout81_floor_sensitivity.json
```
"""

import argparse
import io
import json
import os
import sys
from typing import Any, Dict, List, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
sys.path.insert(0, HERE)

import holdout_eval as H  # noqa: E402

BAND_LEVEL = H.BAND_LEVEL if hasattr(H, "BAND_LEVEL") else {
    "优秀": 3, "良好": 2, "一般": 1, "不匹配": 0}
LEVEL_BAND = {v: k for k, v in BAND_LEVEL.items()}


def _band_by_score(score: float, thr: Dict[str, float]) -> str:
    """按冻结的档位线判档（≥线即进该档，从高到低）✓✓"""
    for name in ("优秀", "良好", "一般"):
        if score >= thr.get(name, float("inf")):
            return name
    return "不匹配"


def _reorder_rate(pairs: List[Tuple[float, float]]) -> Dict[str, Any]:
    """**层内重排一致率** —— 复用评测脚本的口径（人工并列不进分母）✓✓"""
    xs = [p[0] for p in pairs]      # 产品分
    ys = [p[1] for p in pairs]      # 人工档 level
    return H._reordering(xs, ys)


def _agree_rate(items: List[Tuple[float, int]], thr: Dict[str, float]) -> float:
    """整体一致率（产品档 == 人工档）✓✓ —— 复用评测脚本口径 ✓✓"""
    return H._agree(items, thr)


def analyze(frozen: Dict[str, Any], labels: Dict[str, Any],
             floors: List[float], side: str = "定稿") -> Dict[str, Any]:
    """`side` = "定稿"（六件+γ0+护栏0.40 的定稿线）或 "现制"（生产回校线）✓✓

    ⚠️ **现制侧没有自己的档位线** ⇒ 现制档用冻结件里已算好的 `现制档(回校线)`
    （那是**生产登记线**判出来的，不是我重拟的）✓✓ ⇒ 现制侧只在护栏 ≥ 0.60 时
    才有意义（现制护栏本来就是 0.60）✓✓
    """
    prod = {r["name"]: r for r in frozen["产品侧"]}
    thr = frozen["定稿格"]["档位线"]
    names = list(prod)
    if side == "现制":
        s_col, c_col, b_col = "现制分", "现制覆盖度", "现制档(回校线)"
    else:
        s_col, c_col, b_col = "定稿分", "定稿覆盖度", None

    def layer_of(n: str) -> str:
        c = prod[n].get(c_col)
        if c is None:
            return "?"
        if c >= 0.60:
            return "A"
        if c >= 0.40:
            return "B"
        return "C"

    layers = {n: layer_of(n) for n in names}
    lab_band = {n: labels[n]["band"] for n in names if n in labels}
    lab_lvl = {n: BAND_LEVEL[lab_band[n]] for n in lab_band}
    seen = {n: bool(labels[n].get("seen_score")) for n in names if n in labels}

    out: Dict[str, Any] = {}
    for X in floors:
        # 产品侧档位 = 覆盖度 ≥ X 才出分，否则「不匹配」（护栏语义）✓✓
        p_band, p_score = {}, {}
        for n in names:
            c = prod[n].get(c_col)
            s = prod[n].get(s_col)
            if c is None or s is None:
                continue
            p_score[n] = s
            if b_col:                      # 现制：直接用冻结件算好的档位 ✓✓
                p_band[n] = prod[n].get(b_col) if c >= X else "不匹配"
            else:
                p_band[n] = _band_by_score(s, thr) if c >= X else "不匹配"

        scored = [(n, p_score[n], lab_lvl[n]) for n in names
                  if n in lab_band and p_score.get(n) is not None]
        sub_a = [(n, p_score[n], lab_lvl[n]) for n in names
                 if layers[n] == "A" and n in lab_band and p_score.get(n) is not None]
        sub_b = [(n, p_score[n], lab_lvl[n]) for n in names
                 if layers[n] == "B" and n in lab_band and p_score.get(n) is not None]

        def rate(items):
            if not items:
                return None
            return round(sum(1 for n, _, _ in items
                             if p_band[n] == lab_band[n]) / len(items), 4)

        # 层 A 重排（人工档不同的对里，产品先后顺序对不对）✓✓
        re_a = _reorder_rate([(s, l) for _, s, l in sub_a])

        # 层 B：不匹配召回 + 误升档 ✓✓
        b_human_nm = [n for n, _, _ in sub_b if lab_band[n] == "不匹配"]
        b_recall = (round(sum(1 for n in b_human_nm if p_band[n] == "不匹配")
                           / len(b_human_nm), 4) if b_human_nm else None)
        b_false_up = [n for n in b_human_nm if p_band[n] != "不匹配"]
        # 非兜底子集（人工档 ≠ 不匹配）一致率 ✓✓
        nonfallback = [(n, p_score[n], lab_lvl[n]) for n in names
                       if n in lab_band and lab_band[n] != "不匹配"
                       and p_score.get(n) is not None]

        # 全体口径的「不匹配召回」✓✓
        all_nm = [n for n in names if n in lab_band and lab_band[n] == "不匹配"]
        all_recall = (round(sum(1 for n in all_nm if p_band.get(n) == "不匹配")
                             / len(all_nm), 4) if all_nm else None)
        # 层 B 内：「人工=不匹配」与「人工≠不匹配」的覆盖度分布 ⇒
        # **护栏线能不能把这两类分开**？⇒ 重叠 = 护栏解决不了 ⇒ 要动判定层 ✓✓
        b_nm_cov = sorted(prod[n].get("定稿覆盖度") or 0 for n in b_human_nm)
        b_ok_cov = sorted(prod[n].get("定稿覆盖度") or 0 for n in names
                          if layers[n] == "B" and n in lab_band
                          and lab_band[n] != "不匹配")
        overlap = [c for c in b_nm_cov if any(c <= o for o in b_ok_cov)]

        out[f"{X:.2f}"] = {
            "全体_不匹配召回": all_recall,
            "层B_人工不匹配_覆盖度": b_nm_cov,
            "层B_人工非不匹配_覆盖度": b_ok_cov,
            "层B_覆盖度重叠数": len(overlap),
            "层B_覆盖度重叠组": overlap,
            "护栏": X,
            "出分组数": sum(1 for n in names if p_band.get(n, "不匹配") != "不匹配"),
            "档位分布": {b: sum(1 for n in names if p_band.get(n) == b)
                        for b in ("优秀", "良好", "一般", "不匹配")},
            "层A_整体一致率": rate(sub_a),
            "层A_重排一致率": re_a["重排一致率"],
            "层A_重排_可比对": re_a["可比对数"],
            "层A_ρ": (round(H.spearman([s for _, s, _ in sub_a],
                                       [l for _, _, l in sub_a]), 4)
                      if len(sub_a) >= 3 else None),
            "层B_不匹配召回": b_recall,
            "层B_误升档数": len(b_false_up),
            "层B_误升档组": b_false_up,
            "汇总一致率": rate(scored),
            "非兜底子集一致率": rate(nonfallback),
            "纯盲子集占比": (round(sum(1 for n in names
                                       if n in seen and not seen[n]) / len(names), 4)
                             if names else None),
        }
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="留出集 · 覆盖度护栏线敏感性分析（只读）")
    ap.add_argument("--labels", default=os.path.join(
        HERE, "labels", "holdout81_llmproxy.json"))
    ap.add_argument("--freeze-file", default=os.path.join(
        HERE, "holdout", "holdout81_product_scores_final.json"))
    ap.add_argument("--floors", default="0.40,0.45,0.50,0.55,0.60,0.65,0.70",
                    help="要扫的护栏线（逗号分隔）")
    ap.add_argument("--out", default=os.path.join(
        HERE, "holdout", "holdout81_floor_sensitivity.json"))
    args = ap.parse_args()

    if not os.path.exists(args.labels):
        print(f"!! 人工正本不存在：{args.labels}\n"
              "   ⇒ 先合并两份提交 ⇒ exp/merge_holdout_labels.py --expect 81")
        return 2
    frozen = H._read(args.freeze_file)
    labels = H.load_labels(args.labels)
    floors = [float(x) for x in args.floors.split(",") if x.strip()]
    res = analyze(frozen, labels, floors)
    res_cur = analyze(frozen, labels, floors, side="现制")

    crit = H.CRITERIA
    print(f"护栏扫描（判据阈值一字未动 ⇒ 层A重排≥{crit['层A重排一致率_下限'] if '层A重排一致率_下限' in crit else 0.70}"
          f" · 层B召回≥0.70 · 层B误升档=0）✓✓")
    hdr = (f"{'护栏':>5} {'出分':>5} {'层A一致':>8} {'层A重排':>8} {'层Aρ':>7} "
           f"{'层B召回':>8} {'层B误升':>8} {'汇总':>7} {'非兜底':>7} {'全体召回':>8} {'过判据':>6}")
    print(hdr)
    print("-" * len(hdr))
    def _npass(v: Dict[str, Any]) -> int:
        """**过了几条硬判据**（口径与 `holdout_eval.CRITERIA` 一致）✓✓"""
        n = 0
        n += 1 if (v["层A_整体一致率"] or 0) >= 0.75 else 0
        n += 1 if (v["层A_重排一致率"] or 0) >= 0.70 else 0
        n += 1 if (v["层B_不匹配召回"] or 0) >= 0.70 else 0
        n += 1 if v["层B_误升档数"] == 0 else 0
        n += 1 if (v["汇总一致率"] or 0) >= 0.75 else 0
        n += 1 if (v["非兜底子集一致率"] or 0) >= 0.70 else 0
        n += 1 if (v["全体_不匹配召回"] or 0) >= 0.70 else 0
        return n

    for k, v in res.items():
        print(f"{v['护栏']:>5.2f} {v['出分组数']:>5} "
              f"{str(v['层A_整体一致率']):>8} {str(v['层A_重排一致率']):>8} "
              f"{str(v['层A_ρ']):>7} {str(v['层B_不匹配召回']):>8} "
              f"{v['层B_误升档数']:>8} {str(v['汇总一致率']):>7} "
              f"{str(v['非兜底子集一致率']):>7} {str(v['全体_不匹配召回']):>8} "
              f"{_npass(v):>4}/7")

    print("\n【参照】现制回校线侧（生产登记线判出的档位；现制护栏本来就是 0.60）")
    print(hdr)
    print("-" * len(hdr))
    for k, v in res_cur.items():
        print(f"{v['护栏']:>5.2f} {v['出分组数']:>5} "
              f"{str(v['层A_整体一致率']):>8} {str(v['层A_重排一致率']):>8} "
              f"{str(v['层A_ρ']):>7} {str(v['层B_不匹配召回']):>8} "
              f"{v['层B_误升档数']:>8} {str(v['汇总一致率']):>7} "
              f"{str(v['非兜底子集一致率']):>7} {str(v['全体_不匹配召回']):>8} "
              f"{_npass(v):>4}/7")

    doc = {
        "说明": "留出集 · 覆盖度护栏线敏感性分析（**只读**；判据阈值一字未动）",
        "标签来源": os.path.basename(args.labels),
        "⚠️标签性质": ("**代理标注**（ChatGPT + 豆包代理）⇒ 结论为「以代理标签为准」"
                        "⇒ **真人标签回来后必须重跑**"),
        "冻结件": os.path.basename(args.freeze_file),
        "护栏线": frozen["定稿格"]["档位线"],
        "判据": crit,
        "各护栏_定稿线": res,
        "各护栏_现制回校线": res_cur,
    }
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with io.open(args.out, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    print(f"\n落盘：{args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
