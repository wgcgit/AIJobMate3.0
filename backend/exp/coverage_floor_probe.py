# -*- coding: utf-8 -*-
"""立项卡 E：覆盖率护栏下限（0.60 / 0.40）两档实测探针 ✓✓

## 它回答什么 ✓✓

把「覆盖率护栏从 0.60 放宽到 0.40」这**一维**单独拎出来量，
逐档给出：未证明 / 挂不上 / 出分组 / 对外集规模 / 对外四档分布 /
对外一致率 / 矩阵一致率 / ρ，并逐条列出 **0.40 新进对外集的组**与其**真伤**判定。

## 口径纪律 ✓✓（沿用 must 否决模拟 pack §A.0–A.7，不重造）

- **判决一律 vs 合并正本** `exp/labels/anchor50_human.json`；
  r2（`anchor50_human_r2.json`）**只作历史参照**（0.588 / 0.640 那一套）。
- **两个线口径都给、标明**：
  ① **矩阵拟合线**（`ceiling_for` = 样本内最优严格单调线；A.3.3 的 0.824 / 0.885 就在这条线上）
  ② **冻结 PRD 线**（`FROZEN_PRD_LINES` = 57.65 / 45.15 / 33.14；0.471 / 0.580 与
     0.588 / 0.640 都在这条线上）。
- **两个网格都测**：① **现制**（γ=1.0 × 不治地板）② **γ=0 + 全治12**（pack §A.6 推荐格）。
- **零 chat 调用**；只读产物；不写库；不改任何产品代码。
- 产物写**独立目录**（默认 `%TEMP%/aijm_Ecard/`，可用环境变量 `AIJM_ARTIFACT_DIR` 覆盖），
  **不覆盖** `%TEMP%/aijm_caliber` 基线目录。
- 基线逐要求 JSON 走 `aijm_paths.baseline_reqs()`（环境变量 `AIJM_BASELINE_REQS`，
  否则 `%TEMP%/aijm_caliber/aijm_caliber_reqs.json`）⇒ **代码里不写死本机路径** ✓。

## 用法 ✓✓

```bash
cd backend
# 基线 reqs 不在默认位置时（老机器备份），显式传参：
#   --reqs "<基线 reqs.json 的绝对路径>"
# 产物目录想放到别处时：设 AIJM_ARTIFACT_DIR=<目录>（脚本会再建一层 aijm_Ecard）
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/coverage_floor_probe.py
```
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any, Dict, List, Optional, Set

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import aijm_paths  # noqa: E402
from anchor_metrics import load_labels  # noqa: E402
from scale_recal_experiment import (  # noqa: E402
    FROZEN_PRD_LINES, _variant, load_group_rows,
)
from must_veto_sim import (  # noqa: E402
    BANDS, LV, build_scores, ceiling_for, evaluate,
)
from gamma_select_dual_criteria import (  # noqa: E402
    FULL12, cv_dual, ext_self_ceiling, perturb_dual,
)

#: 两档护栏 ✓✓（0.60 = 现制默认；0.40 = 立项卡 E 的提案值）
FLOORS = (0.60, 0.40)

#: 两个网格 ✓✓
GRIDS = (
    ("现制 γ=1.0 × 不治地板", 1.0, []),
    ("γ=0.0 × 全治12（pack §A.6 推荐格）", 0.0, list(FULL12)),
)


# ---------------------------------------------------------------- 小工具


def _band_dist(counter: Dict[str, int]) -> Dict[str, int]:
    return {b: counter.get(b, 0) for b in BANDS}


def _agr_at(sc: Dict[str, float], labels: Dict[str, Dict],
            lines: Dict[str, float], ext: Optional[Set[str]] = None
            ) -> Dict[str, Any]:
    """在指定线上的一致率 ⇒ 「命中/总数=比率」+ 逐组失配清单 ✓✓。

    与 `gamma_select_dual_criteria._agr_at` 同口径（逐位同款），
    这里额外把「失配组」带出来，便于人工核。
    """
    names = [n for n in sc if n in labels]
    if ext is not None:
        names = [n for n in names if n in ext]
    hit = 0
    miss: List[Dict[str, Any]] = []
    for n in names:
        s = sc[n]
        lvl = (3 if s >= lines["优秀"] else
               2 if s >= lines["良好"] else
               1 if s >= lines["一般"] else 0)
        if BANDS[lvl] == labels[n]["band"]:
            hit += 1
        else:
            miss.append({"组": n, "分": round(s, 2),
                         "人工档": labels[n]["band"], "产品档": BANDS[lvl]})
    return {"命中": hit, "总数": len(names),
            "一致率": (hit / len(names)) if names else 0.0,
            "失配": miss}


def _ext_detail(ev: Dict[str, Any], ext: Set[str]) -> Dict[str, Any]:
    """对外集内的假升 / 假杀 / 真伤（人工=优秀/良好 被压档）✓✓。"""
    per = ev["逐组"]
    up = [n for n in ext if n in per and per[n]["序差"] > 0]
    down = [n for n in ext if n in per and per[n]["序差"] < 0]
    zhen = [n for n in down if per[n]["人工档"] in ("优秀", "良好")]
    return {
        "假升": len(up), "假升组": sorted(up),
        "假杀": len(down), "假杀组": sorted(down),
        "真伤": len(zhen), "真伤组": sorted(zhen),
    }


def _zhen_shang_detail(per: Dict[str, Any], names: List[str],
                       human: Dict[str, Dict]) -> List[Dict[str, Any]]:
    """人工=优秀/良好 但产品判低档 的组逐条明细（供核简历原文）✓✓。"""
    out = []
    for n in names:
        p = per.get(n)
        if not p:
            continue
        if p["人工档"] in ("优秀", "良好") and p["序差"] < 0:
            out.append({"组": n, "分": p["分"], "人工档": p["人工档"],
                        "产品档": p["产品档"], "序差": p["序差"]})
    return out


# ---------------------------------------------------------------- 主流程


def run(reqs_path: str, labels_path: str, labels_r2_path: str,
        manifest_path: str, samples_dir: str) -> Dict[str, Any]:
    labels = load_labels(labels_path)
    labels_r2 = load_labels(labels_r2_path)
    groups = load_group_rows(reqs_path)
    manifest = json.load(open(manifest_path, encoding="utf-8"))
    names = [i["name"] for i in manifest["inputs"]
             if i["name"] in labels and i["name"] in groups]
    if len(names) != 50:
        raise SystemExit(f"!! 50 组没凑齐（{len(names)}）⇒ 停下。")

    resume_of = {i["name"]: i.get("resume") for i in manifest["inputs"]}

    # ---- 行级四数（未证明 / 挂不上）——现制原始产物口径 ✓✓
    all_rows = [r for n in names for r in groups[n]]
    n_unproven = sum(1 for r in all_rows if r.get("state") == "简历未证明")
    n_unattached = sum(1 for r in all_rows if not r.get("挂上词表"))

    caps0 = {n: None for n in names}        # S0 = 无否决位（与 pack §A.6 同）

    out: Dict[str, Any] = {
        "元信息": {
            "口径": "判决一律 vs 合并正本 anchor50_human.json；"
                    "r2 仅历史参照",
            "线口径": "矩阵拟合线（样本内最优严格单调线）/ 冻结PRD线 两套都给",
            "reqs": reqs_path, "labels": labels_path, "labels_r2": labels_r2_path,
            "零chat": True, "只读": True,
        },
        "行级四数": {"需求总行数": len(all_rows),
                     "未证明": n_unproven, "挂不上词表": n_unattached},
        "网格": [],
    }

    for tag, gamma, floor_treat in GRIDS:
        spec = _variant(f"g{gamma}", gamma=gamma)
        sc, cov = build_scores(groups, names, spec, floor_treat)
        ceil, thr = ceiling_for(sc, labels, caps0)
        grid_out: Dict[str, Any] = {
            "网格": tag, "γ": gamma, "地板处置": list(floor_treat),
            "线_矩阵拟合": {k: round(v, 4) for k, v in thr.items()},
            "矩阵样本内上限": ceil,
            "档": [],
        }
        ext_by_floor: Dict[float, Set[str]] = {}

        for flr in FLOORS:
            ext = {n for n in names if cov.get(n) is not None and cov[n] >= flr}
            ext_by_floor[flr] = ext
            ev = evaluate(sc, labels, caps0, thr, ext, names)
            cv = cv_dual(sc, labels, caps0, ext)
            p2 = perturb_dual(sc, labels, caps0, ext, sigma=2.0)
            eceil, _ = ext_self_ceiling(sc, labels, caps0, ext)
            de = ev["对外"]["档位分布"]
            hd: Dict[str, int] = {}
            for n in ext:
                hd[labels[n]["band"]] = hd.get(labels[n]["band"], 0) + 1
            reach = all(de.get(b, 0) > 0 for b in BANDS)

            frz = _agr_at(sc, labels, FROZEN_PRD_LINES)
            frz_ext = _agr_at(sc, labels, FROZEN_PRD_LINES, ext)
            frz_r2 = _agr_at(sc, labels_r2, FROZEN_PRD_LINES)
            frz_r2_ext = _agr_at(sc, labels_r2, FROZEN_PRD_LINES, ext)
            frz_r2_mat = _agr_at(sc, labels_r2, thr)
            frz_r2_mat_ext = _agr_at(sc, labels_r2, thr, ext)

            cell = {
                "护栏": flr,
                "未证明": n_unproven,
                "挂不上": n_unattached,
                "出分组": len(ext),
                "对外集规模": len(ext),
                "对外四档分布": _band_dist(de),
                "对外人工档分布": {b: hd.get(b, 0) for b in BANDS},
                "对外四档全可达": reach,
                "对外缺失档": [b for b in BANDS if de.get(b, 0) == 0],
                "对外一致率_矩阵线": ev["对外"]["一致率"],
                "对外一致率_对外自拟合上限": eceil,
                "矩阵一致率_矩阵线": ev["一致率"],
                "矩阵档位分布": _band_dist(ev["档位分布"]),
                "ρ_分": ev["ρ_分"], "ρ_档": ev["ρ_档"],
                "矩阵_假升": ev["假升"], "矩阵_假杀": ev["假杀"],
                "对外_假升假杀真伤": _ext_detail(ev, ext),
                "CV折外矩阵": cv["折外矩阵"], "CV折外矩阵_最小": cv["折外矩阵_最小"],
                "CV折外对外": cv["折外对外"], "CV折外对外_最小": cv["折外对外_最小"],
                "σ2_上限最小": p2["上限最小"],
                "σ2_对外一致率最小": p2["对外一致率最小"],
                "σ2_对外四档全可达率": p2["对外四档全可达率"],
                "判据①一致率": bool(ev["一致率"] >= 0.75 and
                                  ev["对外"]["一致率"] >= 0.75),
                "判据②四档全可达": bool(reach),
                "双判据": bool(ev["一致率"] >= 0.75 and
                             ev["对外"]["一致率"] >= 0.75 and reach),
                "冻结PRD线_合并正本": {
                    "矩阵": f"{frz['命中']}/{frz['总数']}={frz['一致率']:.3f}",
                    "对外": f"{frz_ext['命中']}/{frz_ext['总数']}={frz_ext['一致率']:.3f}",
                    "矩阵数": frz, "对外数": frz_ext,
                },
                "冻结PRD线_r2历史参照": {
                    "矩阵": f"{frz_r2['命中']}/{frz_r2['总数']}={frz_r2['一致率']:.3f}",
                    "对外": f"{frz_r2_ext['命中']}/{frz_r2_ext['总数']}={frz_r2_ext['一致率']:.3f}",
                    "矩阵线_r2": f"{frz_r2_mat['命中']}/{frz_r2_mat['总数']}="
                                 f"{frz_r2_mat['一致率']:.3f}",
                    "矩阵线_r2_对外": f"{frz_r2_mat_ext['命中']}/{frz_r2_mat_ext['总数']}="
                                      f"{frz_r2_mat_ext['一致率']:.3f}",
                },
            }
            grid_out["档"].append(cell)

        # ---- 新进对外集的组（0.40 相对 0.60）逐条 ✓✓
        new_groups: List[Dict[str, Any]] = []
        e60, e40 = ext_by_floor[0.60], ext_by_floor[0.40]
        for n in sorted(e40 - e60):
            g_rows = groups[n]
            must_rows = [r for r in g_rows if r.get("level") == "must"]
            unproven_must = [r for r in must_rows
                             if r.get("state") == "简历未证明"]
            # 该组在 0.60 线下的产品档（用矩阵拟合线）
            lvl = (3 if sc[n] >= thr["优秀"] else
                   2 if sc[n] >= thr["良好"] else
                   1 if sc[n] >= thr["一般"] else 0)
            prod_band = BANDS[lvl]
            human_band = labels[n]["band"]
            new_groups.append({
                "组": n,
                "人工档": human_band,
                "产品档": prod_band,
                "序差": lvl - LV[human_band],
                "一致": prod_band == human_band,
                "覆盖度C": round(cov[n], 4),
                "分": round(sc[n], 2),
                "此前被拦原因": f"覆盖度 C={cov[n]:.4f} < 0.60 ⇒ 覆盖率护栏拦截（不出分与档位）",
                "must总条数": len(must_rows),
                "must未证明条数": len(unproven_must),
                "must未证明明细": [
                    {"req": r.get("req_code"), "text": r.get("text"),
                     "weight": r.get("weight")} for r in unproven_must],
                "真伤": bool(human_band in ("优秀", "良好") and lvl < LV[human_band]),
                "简历文件": resume_of.get(n),
            })
        grid_out["新进对外集的组_0.40vs0.60"] = new_groups
        grid_out["新进组数"] = len(new_groups)
        grid_out["新进组真伤数"] = sum(1 for g in new_groups if g["真伤"])
        # 被拉出对外集的组（护栏只放宽，正常应为 0）
        grid_out["被拉出对外集的组"] = sorted(e60 - e40)
        # 现制口径下人工优秀/良好组被压档的清单（矩阵全量）
        ev_all = evaluate(sc, labels, caps0, thr, None, names)
        grid_out["矩阵全量真伤清单"] = _zhen_shang_detail(
            ev_all["逐组"], names, labels)
        out["网格"].append(grid_out)

    return out


def _print_human(out: Dict[str, Any]) -> None:
    print("=" * 100)
    print("=== 立项卡 E · 覆盖率护栏两档实测（口径：合并正本判决 / 两套线）===")
    print("=" * 100)
    r = out["行级四数"]
    print(f"行级：需求总行 {r['需求总行数']}｜未证明 {r['未证明']}｜挂不上词表 {r['挂不上词表']}")
    for g in out["网格"]:
        print()
        print(f"── 网格：{g['网格']} ──")
        print(f"   矩阵拟合线 {g['线_矩阵拟合']}｜矩阵样本内上限 {g['矩阵样本内上限']:.3f}")
        print("   护栏 | 出分组 | 对外四档(不匹配/一般/良好/优秀) | 人工档 | 对外一致 | 矩阵一致 | ρ分  | ρ档  | CV矩阵/CV对外 | 双判据")
        for c in g["档"]:
            d = c["对外四档分布"]
            hd = c["对外人工档分布"]
            print(f"   {c['护栏']:.2f}  |  {c['出分组']:2d}   | "
                  f"{d['不匹配']}/{d['一般']}/{d['良好']}/{d['优秀']}"
                  f"        | {hd['不匹配']}/{hd['一般']}/{hd['良好']}/{hd['优秀']} |"
                  f"  {c['对外一致率_矩阵线']:.3f}   |  {c['矩阵一致率_矩阵线']:.3f}   |"
                  f" {c['ρ_分']:.4f} | {c['ρ_档']:.4f} |"
                  f" {c['CV折外矩阵']:.3f}/{c['CV折外对外']:.3f} |"
                  f" {'✔' if c['双判据'] else '✘'}")
            print(f"          冻结PRD线：合并正本 矩阵 {c['冻结PRD线_合并正本']['矩阵']}"
                  f"｜对外 {c['冻结PRD线_合并正本']['对外']}"
                  f"　　r2参照 矩阵 {c['冻结PRD线_r2历史参照']['矩阵']}"
                  f"｜对外 {c['冻结PRD线_r2历史参照']['对外']}")
            print(f"          对外假升/假杀/真伤 {c['对外_假升假杀真伤']['假升']}/"
                  f"{c['对外_假升假杀真伤']['假杀']}/{c['对外_假升假杀真伤']['真伤']}"
                  f"｜σ2 下沿 矩阵 {c['σ2_上限最小']:.3f} 对外 {c['σ2_对外一致率最小']:.3f}")
        print(f"   新进对外集（0.40 vs 0.60）：{g['新进组数']} 组｜真伤 {g['新进组真伤数']}"
              f"｜被拉出 {len(g['被拉出对外集的组'])}")
        for ng in g["新进对外集的组_0.40vs0.60"]:
            print(f"     · {ng['组']}｜人工 {ng['人工档']}｜产品 {ng['产品档']}"
                  f"｜C={ng['覆盖度C']}｜分 {ng['分']}｜真伤 {'是' if ng['真伤'] else '否'}"
                  f"｜must未证明 {ng['must未证明条数']}/{ng['must总条数']}")
    print()


def main() -> int:
    ap = argparse.ArgumentParser(description="立项卡E 覆盖率护栏两档实测")
    ap.add_argument("--reqs", default=aijm_paths.baseline_reqs())
    ap.add_argument("--labels", default=os.path.join(
        HERE, "labels", "anchor50_human.json"))
    ap.add_argument("--labels-r2", default=os.path.join(
        HERE, "labels", "anchor50_human_r2.json"))
    ap.add_argument("--manifest", default=os.path.join(
        HERE, "samples", "manifest_anchor50.json"))
    ap.add_argument("--samples-dir", default=os.path.join(HERE, "samples"))
    ap.add_argument("--out-dir", default=aijm_paths.artifact_dir("Ecard"))
    args = ap.parse_args()

    out = run(args.reqs, args.labels, args.labels_r2, args.manifest,
              args.samples_dir)

    os.makedirs(args.out_dir, exist_ok=True)
    p_json = os.path.join(args.out_dir, "coverage_floor_probe.json")
    with open(p_json, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)

    lines = ["# 立项卡 E · 覆盖率护栏两档实测（自动生成，勿手改）", ""]
    for g in out["网格"]:
        lines.append(f"## 网格：{g['网格']}")
        lines.append(f"- 线（矩阵拟合）：{g['线_矩阵拟合']}")
        lines.append(f"- 新进对外集组数：{g['新进组数']}｜真伤：{g['新进组真伤数']}")
        lines.append("")
        lines.append("| 护栏 | 出分组 | 对外四档 | 对外人工档 | 对外一致 | 矩阵一致 | ρ分 | ρ档 |")
        lines.append("|---|---|---|---|---|---|---|---|")
        for c in g["档"]:
            d = c["对外四档分布"]
            hd = c["对外人工档分布"]
            lines.append(
                f"| {c['护栏']:.2f} | {c['出分组']} | "
                f"{d['不匹配']}/{d['一般']}/{d['良好']}/{d['优秀']} | "
                f"{hd['不匹配']}/{hd['一般']}/{hd['良好']}/{hd['优秀']} | "
                f"{c['对外一致率_矩阵线']:.3f} | {c['矩阵一致率_矩阵线']:.3f} | "
                f"{c['ρ_分']:.4f} | {c['ρ_档']:.4f} |")
        lines.append("")
    p_md = os.path.join(args.out_dir, "coverage_floor_probe.md")
    with open(p_md, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    _print_human(out)
    print(f"产物：{p_json}")
    print(f"      {p_md}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
