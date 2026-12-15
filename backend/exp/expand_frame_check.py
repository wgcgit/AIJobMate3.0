# -*- coding: utf-8 -*-
"""**扩样框体检**（只读）⇒ ⇒ 「扩进来的组与原有组可比吗」✓✓⚠️

## 它查什么 ✓✓⚠️

§24 的定案：**universe200 里未用掉的 89 对 = 100% 落在层 C** ⇒ ⇒
⇒ ⇒ **「扩样框」不是「宇宙」，是「宇宙的残渣」** ⇒ ⇒ ⇒ ⇒ **扩样会系统性拉低一致率** ⚠️⚠️⚠️⚠️

⇒ ⇒ 本脚本把这条**做成可复跑的体检**：给一份「某次扩样后的组集」⇒ ⇒ 报：
1. **旧组 vs 新组**的层分布与覆盖度分布 ⇒ ⇒ **偏移多大** ✓✓
2. **未用池**（扩样候选）的层分布 ⇒ ⇒ **池子是不是全低覆盖** ⚠️⚠️
3. **结论**：可扩 / 不可扩（带理由）⇒ ⇒ **不许靠人感觉判断** ✓✓✓

## ⚠️ 依赖 ✓✓

需要一份**离线探针产物**（`aijm_caliber_reqs.json`）⇒ ⇒ **零模型调用** ⇒ ⇒ 可复现 ✓✓
⇒ ⇒ 探针产物默认在系统临时目录下（**不写死盘符**）⇒ ⇒ **用 `--reqs` 传进来** ✓✓

## 用法 ✓✓

```bash
cd backend
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/expand_frame_check.py \
    --reqs "<探针产物>/aijm_caliber_reqs.json" \
    --manifest exp/samples/manifest_holdout126.json \
    --old-manifest exp/samples/manifest_holdout81.json
```
"""
from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
from typing import Any, Dict, List, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
for _p in (HERE, BACKEND):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from criteria_v2_population import from_reqs, layer_of  # noqa: E402

SAMPLES = os.path.join(BACKEND, "exp", "samples")
#: 🔴 **层分布偏移阈值**（新组与旧组的层 C 占比差）⚠️⚠️
#: ⇒ **超过 0.15 ⇒ 判「不可扩」** ⇒ ⇒ 这是**体检线**，不是口径（口径仍要主理人拍）✓✓
SHIFT_LIMIT = 0.15


def _manifest(name: str) -> List[Dict[str, Any]]:
    with open(os.path.join(SAMPLES, name), "r", encoding="utf-8") as fh:
        doc = json.load(fh)
    return list(doc.get("inputs") or [])


def _layer_dist(rows: Dict[str, Dict[str, Any]], names: List[str]) -> Dict[str, Any]:
    cov = [rows[n]["覆盖度"] for n in names if n in rows and rows[n]["覆盖度"] is not None]
    if not cov:
        return {"组数": 0}
    lay = {"A": 0, "B": 0, "C": 0}
    for c in cov:
        lay[layer_of(c)] += 1
    n = len(cov)
    return {"组数": n, "层": lay, "层C占比": lay["C"] / n,
            "覆盖度中位": statistics.median(cov),
            "覆盖度min": min(cov), "覆盖度max": max(cov)}


def ruler_check(probe_manifest: List[Dict[str, Any]],
                probe_rows: Dict[str, Dict[str, Any]],
                frozen_manifest: List[Dict[str, Any]],
                frozen_path: str) -> Dict[str, Any]:
    """🔴 **探针产物是不是同一把尺子** ⇒ ⇒ **与冻结件逐层核对** ✓✓⚠️⚠️

    ## 为什么必须查这条 ⚠️⚠️

    同一个 manifest，**隔几天跑两次探针 ⇒ 43/200 组的覆盖度会变**（实测）⇒ ⇒
    ⇒ ⇒ **「探针产物」本身就会飘** ⇒ ⇒ ⇒ **拿它出读数之前必须先核对尺子** ⚠️⚠️⚠️⚠️

    ⇒ ⇒ 核对口径：**按 (jd, 简历) 对**（不按组名）⇒ ⇒ 层必须逐位相同 ✓✓
    ⇒ ⇒ 不同 ⇒ **说明这把尺子不是冻结件那把 ⇒ ⇒ 读数不可用 ⇒ ⇒ 停下** ⚠️⚠️
    """
    if not frozen_path or not os.path.exists(frozen_path):
        return {"没测到": "找不到冻结件 ⇒ ⇒ 这条在本次运行里属于「没测到」"}
    with open(frozen_path, "r", encoding="utf-8") as fh:
        doc = json.load(fh)
    frozen_rows = doc.get("产品侧") or []
    #: 冻结件：name → (层, 覆盖度)
    fz = {r["name"]: (str(r.get("层") or "")[:1] or None, r.get("定稿覆盖度"))
          for r in frozen_rows if r.get("name")}
    #: 冻结件 manifest：(jd,简历) → name
    fz_pair = {(it["jd"], it["resume"]): it["name"] for it in frozen_manifest}
    #: 探针 manifest：(jd,简历) → 探针组名
    pb_pair = {(it["jd"], it["resume"]): it["name"] for it in probe_manifest}

    ok = bad = missing = 0
    diffs: List[Dict[str, Any]] = []
    for pair, fz_name in fz_pair.items():
        if fz_name not in fz:
            continue
        fz_lay, fz_cov = fz[fz_name]
        pb_name = pb_pair.get(pair)
        if pb_name is None or pb_name not in probe_rows:
            missing += 1
            continue
        cov = probe_rows[pb_name]["覆盖度"]
        pb_lay = layer_of(float(cov))
        if fz_lay and pb_lay == fz_lay:
            ok += 1
        else:
            bad += 1
            diffs.append({"组": fz_name, "探针覆盖度": cov, "冻结件覆盖度": fz_cov,
                          "探针层": pb_lay, "冻结件层": fz_lay})
    verdict = "✅ **同一把尺子**" if bad == 0 else "🔴 **尺子对不上 ⇒ 读数不可用**"
    return {"冻结件": os.path.basename(frozen_path),
            "可比组数": ok + bad, "层一致": ok, "层不一致": bad,
            "探针里没有的组": missing,
            "不一致明细": diffs[:20],
            "结论": verdict,
            "纪律": ("**换上游输入 = 换尺子** ⇒ ⇒ 探针产物也会飘 ⇒ ⇒ "
                     "**出读数前先跑这条核对** ⇒ ⇒ 不一致 ⇒ 停下 ⚠️⚠️✓✓")}


def main() -> int:
    ap = argparse.ArgumentParser(description="扩样框体检（只读）")
    ap.add_argument("--reqs", required=True, help="离线探针产物（主对：旧组 vs 新组）")
    ap.add_argument("--probe-manifest", required=True,
                    help="**探针跑的是哪个 manifest**（用它把组名映射到 (jd,简历) 对）✓✓")
    ap.add_argument("--pool-reqs", default="", help="池子那份探针产物（未用池的层分布）")
    ap.add_argument("--pool-manifest", default="",
                    help="池子那份探针跑的是哪个 manifest")
    ap.add_argument("--used-manifest", action="append", default=[],
                    help="**额外的「已用集」**（可重复）⇒ ⇒ "
                         "池子 = 宇宙 − (旧组 ∪ 新组 ∪ 这些) ⇒ ⇒ "
                         "**不给 ⇒ 池子里会混进 anchor50/dw40 独占的对** ⇒ ⇒ "
                         "层 C 占比会被稀释 ⚠️⚠️（这是本脚本踩过的坑）✓✓")
    ap.add_argument("--frozen", default="exp/holdout/holdout81_product_scores_final.json",
                    help="冻结件（用来核对探针产物是不是同一把尺子）")
    ap.add_argument("--frozen-manifest", default="exp/samples/manifest_holdout81.json",
                    help="冻结件那份 manifest（name ↔ (jd,简历) 的桥）")
    ap.add_argument("--manifest", required=True, help="扩样后的 manifest")
    ap.add_argument("--old-manifest", default="exp/samples/manifest_holdout81.json")
    ap.add_argument("--out", default="exp/holdout/expand_frame_check.json")
    args = ap.parse_args()

    rows = from_reqs(args.reqs)
    new_man = _manifest(os.path.basename(args.manifest))
    old_man = _manifest(os.path.basename(args.old_manifest))
    probe_man = _manifest(os.path.basename(args.probe_manifest))

    #: 🔴 **按 (jd, resume) 对比较，不按组名** ⇒ ⇒
    #: ⇒ 因为探针用的 manifest 可能给的是另一套组名（例：universe200 是 U001…）⚠️
    pair_of_probe = {(it["jd"], it["resume"]): it["name"] for it in probe_man}
    old_pairs = {(it["jd"], it["resume"]) for it in old_man}
    new_pairs = {(it["jd"], it["resume"]) for it in new_man}

    def _names(pairs):
        out = []
        for pr in pairs:
            nm = pair_of_probe.get(pr)
            if nm is None:
                raise SystemExit(f"❌ 探针里没有这个对：{pr} ⇒ 换个 --probe-manifest")
            out.append(nm)
        return out

    old_names = _names(old_pairs)
    added_names = _names(new_pairs - old_pairs)

    old_dist = _layer_dist(rows, old_names)
    new_dist = _layer_dist(rows, added_names)

    #: **池子体检**（可选）⇒ ⇒ 「扩样的候选池本身是什么样」⚠️⚠️
    pool: Dict[str, Any] = {}
    rulers: Dict[str, Any] = {}
    if args.pool_reqs and args.pool_manifest:
        prows = from_reqs(args.pool_reqs)
        pman = _manifest(os.path.basename(args.pool_manifest))
        ppair = {(it["jd"], it["resume"]): it["name"] for it in pman}
        #: 🔴 **池子 = 宇宙 − (旧组 ∪ 新组 ∪ 其它已用集)** ⇒ ⇒
        #: ⇒ 不把 anchor50/dw40 算进来 ⇒ ⇒ 池子里会混进 51 对「锚定集独占」的强样本 ⇒ ⇒
        #: ⇒ **层 C 占比被稀释**（0.747 而不是 1.000）⇒ ⇒ **这是本脚本第一版的坑** ⚠️⚠️✓✓
        used = old_pairs | new_pairs
        for extra in args.used_manifest:
            used |= {(it["jd"], it["resume"]) for it in _manifest(os.path.basename(extra))}
        pool_pairs = [pr for pr in ppair if pr not in used]
        pool_names = [ppair[pr] for pr in pool_pairs]
        pool_dist = _layer_dist(prows, pool_names)
        pool = {"池子对数": len(pool_pairs), **pool_dist,
                "已用集": ([os.path.basename(args.old_manifest),
                            os.path.basename(args.manifest)]
                           + [os.path.basename(x) for x in args.used_manifest])}
        if pool_dist.get("组数") and pool_dist["层C占比"] >= 0.999:
            pool["结论"] = ("🔴 **池子 100% 落层 C** ⇒ ⇒ 「扩样框 = 被剩下的」⇒ ⇒ "
                            "**扩样会系统性拉低一致率** ⇒ ⇒ **池子不可直接用** ⚠️⚠️⚠️⚠️")
        #: 🔴 **尺子核对**（探针产物 vs 冻结件）⇒ ⇒ **出读数前必须过这一关** ✓✓⚠️
        rulers["池子探针"] = ruler_check(pman, prows,
                                         _manifest(os.path.basename(args.frozen_manifest)),
                                         args.frozen)

    shift = None
    verdict = "**没测到**"
    reason = ""
    ruler = ruler_check(probe_man, rows,
                         _manifest(os.path.basename(args.frozen_manifest)),
                         args.frozen)
    rulers["主探针"] = ruler
    if old_dist.get("组数") and new_dist.get("组数"):
        shift = new_dist["层C占比"] - old_dist["层C占比"]
        if abs(shift) > SHIFT_LIMIT:
            verdict = "❌ **不可扩**"
            reason = (f"新组层 C 占比 {new_dist['层C占比']:.3f} vs 旧组 {old_dist['层C占比']:.3f} "
                      f"⇒ 偏移 {shift:+.3f} > 体检线 {SHIFT_LIMIT} ⇒ "
                      f"**扩进来的组与原有组不可比** ⇒ ⇒ 停下查框 ⚠️⚠️")
        else:
            verdict = "✅ **可扩**"
            reason = f"层 C 占比偏移 {shift:+.3f} ≤ 体检线 {SHIFT_LIMIT}"
    #: 🔴 **尺子对不上 ⇒ 上面那个结论一律作废** ⇒ ⇒ 硬停 ⚠️⚠️⚠️⚠️
    ruler_bad = [k for k, v in rulers.items()
                 if isinstance(v, dict) and "层不一致" in v and v.get("层不一致", 0) > 0]
    if ruler_bad:
        verdict = "🔴 **读数作废：探针产物不是冻结件那把尺子**"
        reason = (f"尺子核对不通过：{ruler_bad} ⇒ ⇒ 覆盖度与冻结件逐层对不上 ⇒ ⇒ "
                  f"**本次所有层分布读数不可用** ⇒ ⇒ 先查「换上游输入」⇒ ⇒ 停下 ⚠️⚠️⚠️")

    doc = {
        "说明": "**扩样框体检** ⇒ 「扩进来的组与原有组可比吗」✓✓⚠️",
        "比较口径": "**按 (jd, 简历) 对比较**（不按组名 ⇒ ⇒ 探针用哪套组名都行）✓✓",
        "探针产物": os.path.basename(args.reqs),
        "旧组": {"manifest": os.path.basename(args.old_manifest), **old_dist},
        "新组（扩进来的）": {"manifest": os.path.basename(args.manifest), **new_dist},
        "扩样候选池": pool,
        "尺子核对": rulers,
        "层C占比偏移": shift,
        "体检线": SHIFT_LIMIT,
        "结论": verdict,
        "理由": reason,
        "纪律": ("**体检线是体检线、口径是口径** ⇒ ⇒ 体检线只用来「触发复查」，"
                 "⇒ ⇒ **最终能不能扩，要主理人拍** ⇒ ⇒ 体检不许替代签字 ✓✓✓"),
    }
    out = args.out if os.path.isabs(args.out) else os.path.join(BACKEND, args.out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=1)

    print(f"旧组 {old_dist}")
    print(f"新组 {new_dist}")
    if pool:
        print(f"池子 {pool}")
    print(f"层C占比偏移 {shift} ⇒ {verdict}")
    print(f"  {reason}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
