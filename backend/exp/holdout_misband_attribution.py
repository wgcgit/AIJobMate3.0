# -*- coding: utf-8 -*-
"""留出集 · **错档逐要求归因**（只读）✓✓

## 它回答什么 ✓✓

诊断链已经走到这一步 ✓✓：

1. 护栏扫描 ⇒ **护栏是「必要不充分」**（0.40→0.60：硬判据 2/7→4/7，仍不通过）✓✓
2. 机制解剖 ⇒ **「不匹配」只由护栏产生**；护栏分不开层 B 两类（覆盖度重叠 8 组）✓✓
3. 乐观上界 ⇒ **线拟到最优也只 5/7** ⇒ 病根在**分数表达力**，不在「线」✓✓

⇒ 剩下的唯一杠杆是 **「分数怎么来」**（判定层 A1–A6 的信号）⇒
⇒ 但「分数表达力不够」是**诊断**，不是**方案** ⇒ 得知道**到底哪条要求在顶分/压分** ✓✓

⇒ ⇒ **本脚本把错档组逐条摊开**：
* **过度升档**组 ⇒ 谁把分顶上去？（高权重 × 高状态分的项 + 它们的挂靠依据/信号）✓✓
* **过度降档**组 ⇒ 谁把分压下来？（**s=1 占分母不贡献** 的项 + **未证明压覆盖度** 的项）✓✓

⇒ 产物 = **判定层改造清单的底稿**（也是真人标注「该重点看哪里」的清单）✓✓

## 口径纪律 ✓✓

* **先对账再分析** ⇒ 用逐要求行重算的 (S, C) 必须与冻结件**逐位相同**
  （差 > 1e-6 ⇒ **不是同一格口径** ⇒ **硬停**，不出结论）✓✓
* **只读**：不写库、不改产品代码、不改判据、不改冻结件 ✓✓
* 标签默认是**代理标注**批次 ⇒ 结论以代理标签为准 ⇒ **真人标签回来后必须重跑** ✓✓
* **不改判据**：本脚本不判「过不过」，只回答「错在哪条要求」 ✓✓

## 用法 ✓✓

```bash
cd backend
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/holdout_misband_attribution.py \
  --reqs "<绝对路径>/aijm_caliber_reqs.json" \
  --labels exp/labels/holdout81_llmproxy.json \
  --freeze-file exp/holdout/holdout81_product_scores_final.json \
  --out exp/holdout/holdout81_misband_attribution.json
```

⚠️ `--reqs` **必须给绝对路径**（仓库内不写死盘符路径 ⇒ 不破仓库卫生测试）✓✓
"""

from __future__ import annotations

import argparse
import io
import json
import os
import sys
from collections import Counter
from typing import Any, Dict, List, Optional, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, BACKEND)

import holdout_bandline_oracle as O  # noqa: E402
import holdout_eval as H  # noqa: E402
from scale_recal_experiment import load_group_rows, recompute  # noqa: E402

BAND_LEVEL = {"优秀": 3, "良好": 2, "一般": 1, "不匹配": 0}
BAND_ORDER = ["不匹配", "一般", "良好", "优秀"]

#: **定稿格**的聚合口径（γ=0 ⇒ S = S_raw × C；现制贡献曲线）✓✓
FINAL_SPEC = {
    "name": "定稿格（六件 · γ=0 · 现制贡献曲线）",
    "k1": 1.0, "k2": 1.0, "wmode": "linear",
    "c4": 0.75, "c3": 0.50, "c2": 0.25, "c1": 0.00,
    "s1_excl": False, "gamma": 0.0,
}
CURVE = {5: 1.00, 4: 0.75, 3: 0.50, 2: 0.25, 1: 0.00}


def _in_judged(r: Dict[str, Any]) -> bool:
    """`recompute` 同款口径：哪些行进 J（占分母）✓✓"""
    st, sc = r.get("state"), r.get("score")
    gate, gstate = bool(r.get("is_gate")), r.get("gate_state")
    if st in ("未满足", "未证明", "不满足"):
        return False
    if gate and gstate in ("不满足", "未证明"):
        return False
    return sc is not None


def _req_view(r: Dict[str, Any], contribution: Optional[float] = None) -> Dict[str, Any]:
    """一条要求的「可读视图」✓✓ —— 人工核对时只看这几列就够 ✓✓"""
    v = {
        "req": r.get("req_code"),
        "要求原文": r.get("text"),
        "状态": r.get("state"),
        "判定分": r.get("score"),
        "层级": r.get("level"),
        "权重": r.get("weight"),
        "挂靠方式": r.get("挂靠方式"),
        "挂靠依据": r.get("挂靠依据"),
        "挂靠说明": r.get("挂靠说明"),
        "能力标签": r.get("tag_name"),
        "检索用词": r.get("检索用词"),
    }
    if contribution is not None:
        v["分数贡献"] = round(contribution, 4)
    return v


def analyze(reqs_path: str, labels_path: str, freeze_path: str) -> Dict[str, Any]:
    groups = load_group_rows(reqs_path)
    frozen = json.load(io.open(freeze_path, encoding="utf-8"))
    labels = H.load_labels(labels_path)
    prod = {r["name"]: r for r in frozen["产品侧"]}

    # ---- ① 先对账：逐组重算 (S, C) 必须与冻结件一致 ✓✓
    # ⚠️ 重放产物里可能还有**留出集之外**的组（扩样时把 200 组宇宙一起跑了）
    # ⇒ ⇒ **只认冻结件里的组名**，其余忽略 ✓✓
    extra = sorted(set(groups) - set(prod))
    groups = {k: v for k, v in groups.items() if k in prod}
    recomputed: Dict[str, Tuple[float, float]] = {}
    bad: List[str] = []
    for name, rows in groups.items():
        s, c = recompute(rows, FINAL_SPEC)
        if s is None:
            continue
        recomputed[name] = (s, c)
        f = prod.get(name)
        if not f:
            bad.append(f"{name}：冻结件里没有这组")
            continue
        if abs(s - (f.get("定稿分") or 0)) > 1e-6 or abs(c - (f.get("定稿覆盖度") or 0)) > 1e-6:
            bad.append(f"{name}：重算 S={s:.6f}/C={c:.6f} vs 冻结 "
                       f"S={f.get('定稿分')}/C={f.get('定稿覆盖度')}")
    if bad:
        raise SystemExit("!! 对账失败 ⇒ 不是同一格口径 ⇒ 硬停，不出结论：\n   "
                         + "\n   ".join(bad[:10]))
    missing = sorted(set(prod) - set(recomputed))
    if missing:
        raise SystemExit("!! 冻结件里有组在重放产物里没有 ⇒ 硬停："
                         + ", ".join(missing[:10]))

    # ---- ② 逐组拆：贡献分解 + 错档方向 ✓✓
    groups_out: List[Dict[str, Any]] = []
    for name, rows in sorted(groups.items()):
        s, c = recomputed[name]
        f = prod[name]
        p_band = f.get("定稿档(定稿线)")   # 直接取冻结件的档位列 ✓✓
        h_band = (labels.get(name) or {}).get("band")
        if not p_band or not h_band:
            continue
        j_rows = [(r, (r.get("weight") or 0.0) * CURVE.get(r.get("score"), 0.0))
                  for r in rows if _in_judged(r)]
        j_weight = sum((r.get("weight") or 0.0) for r in rows if _in_judged(r))
        denom = j_weight if j_weight > 0 else 1.0
        contrib = []
        for r, cv in j_rows:
            contrib.append((r, 100.0 * cv / denom * c))
        contrib.sort(key=lambda x: -x[1])
        top = [{"要求": _req_view(r, cv), "贡献占比": round(cv / (s or 1.0), 4)}
               for r, cv in contrib[:8] if cv > 0]
        # 压分两类：s=1（占分母不贡献） / 未证明（压覆盖度）✓✓
        s1 = sorted([r for r in rows if _in_judged(r) and r.get("score") == 1],
                    key=lambda r: -(r.get("weight") or 0))
        unproven = sorted([r for r in rows if not _in_judged(r)],
                          key=lambda r: -(r.get("weight") or 0))
        d = BAND_LEVEL[p_band] - BAND_LEVEL[h_band]
        groups_out.append({
            "组": name,
            "定稿分": round(s, 4), "定稿覆盖度": round(c, 4),
            "产品档": p_band, "人工档": h_band,
            "错档方向": "一致" if d == 0 else ("过度升档" if d > 0 else "过度降档"),
            "错档档数": d,
            "层": "A" if c >= 0.60 else ("B" if c >= 0.40 else "C"),
            "顶分项": top,
            "压分项_s1占分母": [_req_view(r) for r in s1[:6]],
            "压分项_未证明压覆盖度": [_req_view(r) for r in unproven[:6]],
            "项数": len(rows),
            "J内项数": len(j_rows),
        })

    # ---- ②b **线能救 vs 必须动判定层** 的分界 ✓✓
    # ⇒ 用**样本内最优线**再判一次 ⇒ 分成两类 ✓✓：
    #   · 「线可修」：换条线就对上了 ⇒ 属**刻度/线**问题（已被 oracle 证明整体救不活）
    #   · 「真交错」：换了线仍不对 ⇒ 属**判定层信号**问题 ⇒ 才是改造清单的真靶子 ✓✓
    best_thr = O.oracle(prod, labels, 0.40, max_cand=40)["最优线"]
    for g in groups_out:
        s_g, c_g = g["定稿分"], g["定稿覆盖度"]
        band_best = ("不匹配" if c_g < 0.40 else
                     O._band_by_score(s_g, best_thr))
        g["样本内最优线档"] = band_best
        g["最优线下是否对上"] = (band_best == g["人工档"])
        g["归类"] = ("一致" if g["错档方向"] == "一致" else
                    ("线可修" if g["最优线下是否对上"] else "真交错"))

    # ---- ③ 汇总模式（改造清单的骨架）✓✓
    up = [g for g in groups_out if g["错档方向"] == "过度升档"]
    down = [g for g in groups_out if g["错档方向"] == "过度降档"]
    patterns: Dict[str, Any] = {
        "错档组数": len(up) + len(down),
        "过度升档组数": len(up),
        "过度降档组数": len(down),
        "升档组_顶层项挂靠方式": dict(Counter(
            t["要求"]["挂靠方式"] for g in up for t in g["顶分项"][:3]
            if t["要求"].get("挂靠方式"))),
        "升档组_顶层项层级": dict(Counter(
            t["要求"]["层级"] for g in up for t in g["顶分项"][:3]
            if t["要求"].get("层级"))),
        "升档组_顶层项判定分": dict(Counter(
            t["要求"]["判定分"] for g in up for t in g["顶分项"][:3]
            if t["要求"].get("判定分") is not None)),
        "降档组_s1占分母项层级": dict(Counter(
            r["层级"] for g in down for r in g["压分项_s1占分母"]
            if r.get("层级"))),
        "降档组_未证明项层级": dict(Counter(
            r["层级"] for g in down for r in g["压分项_未证明压覆盖度"]
            if r.get("层级"))),
    }
    # 层 A 错档的方向分布（判据卡点就在层 A）✓✓
    layer_a = [g for g in groups_out if g["层"] == "A"]
    patterns["层A_线可修组数"] = sum(1 for g in layer_a if g["归类"] == "线可修")
    patterns["层A_真交错组数"] = sum(1 for g in layer_a if g["归类"] == "真交错")
    patterns["全体_线可修组数"] = sum(1 for g in groups_out if g["归类"] == "线可修")
    patterns["全体_真交错组数"] = sum(1 for g in groups_out if g["归类"] == "真交错")
    patterns["真交错组清单"] = [
        {"组": g["组"], "层": g["层"], "人工档": g["人工档"], "产品档": g["产品档"],
         "样本内最优线档": g["样本内最优线档"], "定稿分": g["定稿分"],
         "定稿覆盖度": g["定稿覆盖度"],
         "顶分项": [t["要求"] for t in g["顶分项"][:3]]}
        for g in groups_out if g["归类"] == "真交错"]
    patterns["样本内最优线"] = best_thr
    patterns["层A_一致组数"] = sum(1 for g in layer_a if g["错档方向"] == "一致")
    patterns["层A_过度升档组数"] = sum(1 for g in layer_a if g["错档方向"] == "过度升档")
    patterns["层A_过度降档组数"] = sum(1 for g in layer_a if g["错档方向"] == "过度降档")
    patterns["层A_错档档数分布"] = dict(Counter(
        g["错档档数"] for g in layer_a if g["错档档数"] != 0))

    return {
        "说明": "留出集 · 错档逐要求归因（只读）",
        "⚠️标签性质": "**代理标注**（ChatGPT + 豆包代理）⇒ 结论以代理标签为准 ⇒ 真人标签回来后必须重跑",
        "口径": FINAL_SPEC,
        "对账": {"重算组数": len(recomputed), "冻结件组数": len(prod),
                 "不一致组数": 0, "忽略的集外组数": len(extra),
                 "忽略的集外组名": extra[:30]},
        "汇总模式": patterns,
        "逐组": groups_out,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="留出集 · 错档逐要求归因（只读）")
    ap.add_argument("--reqs", required=True, help="逐要求行产物（绝对路径）")
    ap.add_argument("--labels", default=os.path.join(HERE, "labels", "holdout81_llmproxy.json"))
    ap.add_argument("--freeze-file", default=os.path.join(
        HERE, "holdout", "holdout81_product_scores_final.json"))
    ap.add_argument("--out", default=os.path.join(
        HERE, "holdout", "holdout81_misband_attribution.json"))
    args = ap.parse_args()

    if not os.path.exists(args.reqs):
        print(f"!! 找不到逐要求行产物：{args.reqs}")
        return 2
    res = analyze(args.reqs, args.labels, args.freeze_file)
    p = res["汇总模式"]
    print("错档逐要求归因（只读 · 已对账）✓✓")
    print(f"  错档组 {p['错档组数']}（升 {p['过度升档组数']} / 降 {p['过度降档组数']}）"
          f"  层A：一致 {p['层A_一致组数']} / 升 {p['层A_过度升档组数']} / 降 {p['层A_过度降档组数']}")
    print(f"  升档组顶层项 · 挂靠方式 {p['升档组_顶层项挂靠方式']}")
    print(f"  升档组顶层项 · 层级     {p['升档组_顶层项层级']}")
    print(f"  降档组 s1 占分母项 · 层级 {p['降档组_s1占分母项层级']}")
    print(f"  降档组 未证明项 · 层级     {p['降档组_未证明项层级']}")
    print(f"  层A 错档档数分布 {p['层A_错档档数分布']}")
    print(f"  分界：层A 线可修 {p['层A_线可修组数']} / 真交错 {p['层A_真交错组数']}"
          f"   （全体 线可修 {p['全体_线可修组数']} / 真交错 {p['全体_真交错组数']}）")
    print(f"  样本内最优线 {p['样本内最优线']}")
    print("  真交错组清单：")
    for row in p["真交错组清单"]:
        print(f"    {row['组']}（{row['层']}）人工 {row['人工档']} / 产品 {row['产品档']}"
              f" / 最优线 {row['样本内最优线档']}  分 {row['定稿分']:.1f}"
              f" 覆 {row['定稿覆盖度']:.2f}")
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with io.open(args.out, "w", encoding="utf-8") as fh:
        json.dump(res, fh, ensure_ascii=False, indent=1)
    print(f"\n落盘：{args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
