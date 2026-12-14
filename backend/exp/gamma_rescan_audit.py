"""治理后 γ 族重扫 · 候选重审（离线零 chat 调用）

## 背景 ✓ ✓

「蹭证治理批」（commit 0adb2e9，词表层四处信号治理）落地后，
γ=0.1 上次出局的 6 失配组里只有 2 类被治（A2 UI-UX 三连、A4 数据看板），
另 3 条是**判定层地板**（A1 接口测试 s=5 / A3 精通SQL s=3 / A7 慢查询 s=2）。

本脚本在**治理后新基线**上重审候选刻度变体：
1. 每个候选 ⇒ 可达上限档位线 ⇒ 逐组失配（产品档 ≠ 人工档）清单；
2. 每个失配组 ⇒ 逐要求行明细（level/weight/state/s/锚/挂靠依据），
   人工可拿简历原文核对；
3. **地板反事实**：把 A1/A3/A7（及未治的 A5/A6）这些行**贡献归零**
   （score→0，保留在 J、不动 state ⇒ 隔离「托分」这一个变量），
   看候选的上限与失配组是否被修 ⇒ 直接回答「地板是否仍在托分」。

## 口径纪律 ✓ ✓

- 人工正本 = `exp/labels/anchor50_human.json`（**合并正本**，非 r2）；
- 变体重算复用 `exp/scale_recal_experiment.py` 的 `recompute` 与
  `exp/anchor_metrics.py` 的 `fit_thresholds`/`assign_band`（同一把尺子）；
- **零 chat 调用**（纯离线重算）；只读既有产物，不写库。

## 用法 ✓ ✓

```bash
cd backend
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/gamma_rescan_audit.py \
  --reqs "D:/tmp/aijm_caliber_zhilil_backup/post3/aijm_caliber_reqs.json" \
  --probe "D:/tmp/aijm_caliber_zhilil_backup/post3/aijm_caliber_probe.json"
```
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any, Dict, List, Optional, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from anchor_metrics import (  # noqa: E402
    BAND_LEVEL, assign_band, fit_thresholds, load_labels,
)
from scale_recal_experiment import (  # noqa: E402
    FROZEN_PRD_LINES, _variant, load_group_rows, recompute,
)

#: 现制贡献曲线（生产 scoring.aggregate 同款）
CURVE = {5: 1.00, 4: 0.75, 3: 0.50, 2: 0.25, 1: 0.00}

#: γ 审计移交的判定层蹭证行（治理后仍托分的那几条）—— 地板反事实的目标集
FLOOR_ROWS: List[Dict[str, str]] = [
    {"组": "软件测试_04_cross_03_java_brief", "req": "R19",
     "标签": "A1 接口测试 s=5（判定层地板）"},
    {"组": "数据分析_04_cross_14_operation", "req": "R13",
     "标签": "A3 精通SQL s=3（判定层地板）"},
    {"组": "后端开发_03_cross_19_test_in_dev", "req": "R12",
     "标签": "A7 慢查询 s=2（判定层地板）"},
]

#: 治理批「毒词与真证同源」两条（不在地板反事实的目标集，但同族，一并可查）
UNTREATED_ROWS: List[Dict[str, str]] = [
    {"组": "后端开发_03_cross_19_test_in_dev", "req": "R09",
     "标签": "A5 仅 Boot 判 Spring Cloud s=4（毒词同源）"},
    {"组": "后端开发_03_cross_19_test_in_dev", "req": "R01",
     "标签": "A6 无订单判订单架构 s=3（毒词同源）"},
    {"组": "后端开发_03_cross_19_test_in_dev", "req": "R02",
     "标签": "A6 无订单判订单开发 s=3（毒词同源）"},
]

#: A2 治理残差（UI-UX_04 三行仍 /4：信号『规范』与真设计师同源，摘不掉）
A2_RESIDUE_ROWS = [
    ("UI-UX设计_04_cross_08_frontend2", "R06"),
    ("UI-UX设计_04_cross_08_frontend2", "R07"),
    ("UI-UX设计_04_cross_08_frontend2", "R08"),
]

#: **地板治理情景** —— 每条 = 一批「蹭证行的贡献归零」的反事实 ✓✓
SCENARIOS: List[Dict[str, Any]] = [
    {"名": "S1 治A1（接口测试行）",
     "行": [("软件测试_04_cross_03_java_brief", "R19")]},
    {"名": "S2 治A3（精通SQL行）",
     "行": [("数据分析_04_cross_14_operation", "R13")]},
    {"名": "S3 治A7（慢查询行）",
     "行": [("后端开发_03_cross_19_test_in_dev", "R12")]},
    {"名": "S4 治A5+A6（Boot/订单三行）",
     "行": [("后端开发_03_cross_19_test_in_dev", "R09"),
          ("后端开发_03_cross_19_test_in_dev", "R01"),
          ("后端开发_03_cross_19_test_in_dev", "R02")]},
    {"名": "S5 治A5+A6+A7（后端组全治）",
     "行": [("后端开发_03_cross_19_test_in_dev", "R09"),
          ("后端开发_03_cross_19_test_in_dev", "R01"),
          ("后端开发_03_cross_19_test_in_dev", "R02"),
          ("后端开发_03_cross_19_test_in_dev", "R12")]},
    {"名": "S6 治A2残差（UI-UX_04 三行）",
     "行": list(A2_RESIDUE_ROWS)},
    {"名": "S7 全治（A1+A3+A5+A6+A7+A2残差）",
     "行": [("软件测试_04_cross_03_java_brief", "R19"),
          ("数据分析_04_cross_14_operation", "R13"),
          ("后端开发_03_cross_19_test_in_dev", "R09"),
          ("后端开发_03_cross_19_test_in_dev", "R01"),
          ("后端开发_03_cross_19_test_in_dev", "R02"),
          ("后端开发_03_cross_19_test_in_dev", "R12")] + list(A2_RESIDUE_ROWS)},
]


#: 地板反事实的语义（由 --mode 覆盖）✓✓ —— outJ=诚实 / inJ=中间态代理 ✓✓
MODE: str = "outJ"


def _in_judged(row: Dict[str, Any]) -> bool:
    """复刻生产 J 判据（不含 s=1 逐出变体）✓✓。"""
    if row.get("state") == "简历未证明":
        return False
    if row.get("is_gate") and (row.get("gate_state") or "未提及") == "未提及":
        return False
    return True


def score_groups(groups: Dict[str, List[Dict[str, Any]]],
                 names: List[str], spec: Dict[str, Any],
                 zero_rows: Optional[Tuple[str, str]] = None,
                 zero_set: Optional[frozenset] = None,
                 mode: str = "outJ"
                 ) -> Dict[str, Tuple[Optional[float], float]]:
    """重算每组分（+覆盖度）✓✓。

    `zero_rows` = (组, req_code) 时该行被判「治了」；
    `zero_set` = {(组, req_code), ...} 时该集合内所有行被判「治了」。

    ⚠️ **两种「治」的语义，结论差别很大** ✓✓ —— 必须显式区分：

    - `mode="outJ"`（**诚实语义 / 生产可达**，默认）✓✓：
      该行 `state` 改成「简历未证明」⇒ **离开 J**（分母变小、覆盖度 C 也变）。
      这就是真正把一条假证从简历里拿掉会发生的事 ✓✓。
    - `mode="inJ"`（**中间态代理 / 物理不可实现**）✓✓：
      只把 `score` 归到 1，**保留在 J、不动 state** ⇒ 覆盖度 C 不变，
      只隔离「分数贡献」这一个变量。
      ⚠️ 它会**系统性高估**「假证 ⇒ 降分」的效果：
      低分 must 行出 J 后会**抬高剩余 J 的均值** ⇒ 聚合分可能几乎不降
      （例：数据分析_04 的「精通SQL」s=3，outJ 下 S_raw 49.49→49.36，
      inJ 下却 49.49→39.54）⇒ **inJ 下的结论不可直接采信** ✓✓。
    """
    out: Dict[str, Tuple[Optional[float], float]] = {}
    for n in names:
        rows = groups[n]
        if zero_rows is not None or zero_set is not None:
            def _z(r: Dict[str, Any]) -> Dict[str, Any]:
                k = (r.get("组"), r.get("req_code"))
                hit = (zero_rows is not None and k == zero_rows) or \
                      (zero_set is not None and k in zero_set)
                if not hit:
                    return r
                if mode == "outJ":
                    return {**r, "state": "简历未证明", "score": None}
                return {**r, "score": 1}
            rows = [_z(r) for r in rows]
        out[n] = recompute(rows, spec)
    return out


def band_of(score: Optional[float], thr: Dict[str, float]) -> Optional[str]:
    if score is None:
        return None
    return assign_band(score, thr)


def ceiling_of(scored: List[Tuple[str, float, int]]) -> Tuple[Dict[str, float], float]:
    return fit_thresholds(scored)


def judge(names: List[str], labels: Dict[str, Dict],
          sc: Dict[str, Tuple[Optional[float], float]]
          ) -> Tuple[Dict[str, float], float, Dict[str, Dict[str, Any]]]:
    """⇒ (上限线, 上限, 逐组明细) ✓✓。"""
    scored = [(n, sc[n][0], BAND_LEVEL[labels[n]["band"]])
              for n in names if sc[n][0] is not None]
    thr, av = ceiling_of(scored)
    detail: Dict[str, Dict[str, Any]] = {}
    for n in names:
        s = sc[n][0]
        human = labels[n]["band"]
        prod = band_of(s, thr)
        if prod is None:
            continue
        detail[n] = {
            "分": round(s, 2), "覆盖度": round(sc[n][1], 4),
            "人工档": human, "产品档": prod,
            "一致": prod == human,
            "序差": BAND_LEVEL.get(prod, 0) - BAND_LEVEL.get(human, 0),
        }
    return thr, av, detail


def print_group_detail(groups: Dict[str, List[Dict[str, Any]]],
                       name: str, sc: Tuple[Optional[float], float],
                       detail: Dict[str, Any]) -> None:
    rows = groups[name]
    s_raw, c = sc
    jw = sum((r.get("weight") or 0.0) for r in rows if _in_judged(r))
    total = sum((r.get("weight") or 0.0) for r in rows)
    print(f"\n  ===== {name} =====")
    print(f"    人工档={detail['人工档']} 产品档={detail['产品档']} "
          f"分={s_raw:.2f} C={c:.4f} J权重={jw:.4f}/{total:.4f}")
    for r in rows:
        w = r.get("weight") or 0.0
        in_j = _in_judged(r)
        s = r.get("score")
        contrib = (w * CURVE[s] / jw * 100) if (in_j and s is not None and jw > 0) else None
        print(f"      [{'J ' if in_j else '出J'}] {r.get('req_code')} "
              f"{(r.get('text') or '')[:26]:<28} level={r.get('level'):<5} "
              f"w={w:.4f} {r.get('state')} s={s} "
              f"贡献%={('%.2f' % contrib) if contrib is not None else '-':>6} "
              f"锚={r.get('tag_name') or '-'} | {r.get('挂靠说明') or '-'}")


def main() -> int:
    ap = argparse.ArgumentParser(description="治理后 γ 族候选重审（离线零调用）")
    ap.add_argument("--reqs", default=(
        "D:/tmp/aijm_caliber_zhilil_backup/post3/aijm_caliber_reqs.json"))
    ap.add_argument("--probe", default=(
        "D:/tmp/aijm_caliber_zhilil_backup/post3/aijm_caliber_probe.json"))
    ap.add_argument("--labels", default=os.path.join(
        HERE, "labels", "anchor50_human.json"))
    ap.add_argument("--manifest", default=os.path.join(
        HERE, "samples", "manifest_anchor50.json"))
    ap.add_argument("--out", default="", help="落盘 JSON 路径")
    ap.add_argument("--mode", choices=["outJ", "inJ"], default="outJ",
                    help="地板反事实语义：outJ=诚实（判未证明，出J，生产可达）/ "
                         "inJ=中间态代理（score→1，留J，物理不可实现）")
    args = ap.parse_args()
    global MODE
    MODE = args.mode
    print(f"### 地板反事实语义 = {MODE} "
          f"({'outJ=诚实：判未证明⇒出J，覆盖度C也变' if MODE == 'outJ' else 'inJ=中间态代理：score→1⇒留J，覆盖度C不变'})")

    labels = load_labels(args.labels)
    groups = load_group_rows(args.reqs)
    manifest = json.load(open(args.manifest, encoding="utf-8"))
    names = [i["name"] for i in manifest["inputs"]
             if i["name"] in labels and i["name"] in groups]
    res_by_name = {i["name"]: i for i in manifest["inputs"]}
    if len(names) != 50:
        print(f"!! 50 组没凑齐（{len(names)}）⇒ 数据源不完整，停下。")
        return 2

    # 候选集：现制基线 + 派单点名（γ=0.1 / γ=0.75）+ 上限定级头部
    cands: List[Dict[str, Any]] = [
        {"名": "现制（基线）", "spec": _variant("现制（基线）")},
        {"名": "C γ=0.0", "spec": _variant("C γ=0.0", gamma=0.0)},
        {"名": "C γ=0.05", "spec": _variant("C γ=0.05", gamma=0.05)},
        {"名": "C γ=0.1", "spec": _variant("C γ=0.1", gamma=0.1)},
        {"名": "C γ=0.2", "spec": _variant("C γ=0.2", gamma=0.2)},
        {"名": "C γ=0.75", "spec": _variant("C γ=0.75", gamma=0.75)},
    ]

    out_doc: Dict[str, Any] = {}

    print("=" * 110)
    print("=== 治理后基线（post3）· 候选逐一：上限 / 失配组 / 地板反事实 ===")
    print("=" * 110)

    base_sc = score_groups(groups, names, cands[0]["spec"])
    base_thr, base_av, base_detail = judge(names, labels, base_sc)
    print(f"\n【现制（基线）】上限 {base_av:.3f} 线="
          f"{ {k: round(v, 2) for k, v in base_thr.items()} }")
    miss_base = [n for n, d in base_detail.items() if not d["一致"]]
    print(f"  失配组 {len(miss_base)}：")
    for n in miss_base:
        d = base_detail[n]
        kind = "假升" if d["序差"] > 0 else ("假杀" if d["序差"] < 0 else "同档不同序")
        print(f"    {n}: 人工={d['人工档']} 产品={d['产品档']} 分={d['分']} "
              f"C={d['覆盖度']} ⇒ {kind}")
    out_doc["基线"] = {"上限": base_av, "线": base_thr,
                       "失配": {n: base_detail[n] for n in miss_base}}

    # ---- 基线（现制）在各地板治理情景下的表现 ✓✓
    base_scen: Dict[str, Any] = {}
    for s in SCENARIOS:
        zset = frozenset(s["行"])
        sc2 = score_groups(groups, names, cands[0]["spec"], zero_set=zset, mode=MODE)
        thr2, av2, det2 = judge(names, labels, sc2)
        m2 = [n for n, d in det2.items() if not d["一致"]]
        up2 = [n for n in m2 if det2[n]["序差"] > 0]
        down2 = [n for n in m2 if det2[n]["序差"] < 0]
        print(f"  [基线情景 {s['名']}] 上限 {base_av:.3f}→{av2:.3f}；"
              f"失配 {len(miss_base)}→{len(m2)}（假升 {len(up2)}/假杀 {len(down2)}）")
        base_scen[s["名"]] = {
            "上限前": base_av, "上限后": av2, "线后": thr2,
            "失配数前": len(miss_base), "失配数后": len(m2),
            "假升后": up2, "假杀后": down2,
            "失配后": {n: det2[n] for n in m2},
        }
    out_doc["基线"]["地板治理情景"] = base_scen

    for cand in cands[1:]:
        name, spec = cand["名"], cand["spec"]
        sc = score_groups(groups, names, spec)
        thr, av, detail = judge(names, labels, sc)
        miss = [n for n, d in detail.items() if not d["一致"]]
        up = [n for n in miss if detail[n]["序差"] > 0]
        down = [n for n in miss if detail[n]["序差"] < 0]
        print("\n" + "=" * 110)
        print(f"【{name}】上限 {av:.3f}（门槛 0.75 ⇒ "
              f"{'过线 ★' if av >= 0.75 else '未过'}） 线="
              f"{ {k: round(v, 2) for k, v in thr.items()} }")
        # 相对基线的翻转
        flips = []
        for n in names:
            b = base_detail.get(n, {})
            v = detail.get(n, {})
            if b.get("产品档") != v.get("产品档"):
                flips.append((n, b.get("产品档"), v.get("产品档"),
                              b.get("人工档"), b.get("分"), v.get("分")))
        print(f"  相对基线翻档 {len(flips)} 组；失配组 {len(miss)}"
              f"（假升 {len(up)} / 假杀 {len(down)}）")
        for n, bb, vb, hb, bs, vs in flips:
            tag = ("假升" if (BAND_LEVEL.get(vb, 0) > BAND_LEVEL.get(hb, 0)
                              and vb != hb)
                   else ("假杀" if (BAND_LEVEL.get(vb, 0) < BAND_LEVEL.get(hb, 0)
                                    and vb != hb) else "同档"))
            print(f"    翻 {n}: {bb}→{vb}（人工={hb}，分 {bs}→{vs}）⇒ {tag}")
        print(f"  失配组清单（产品档 ≠ 人工档）：")
        for n in sorted(miss, key=lambda x: -detail[x]["序差"]):
            d = detail[n]
            kind = "假升" if d["序差"] > 0 else "假杀"
            print(f"    {n}: 人工={d['人工档']} 产品={d['产品档']} 分={d['分']} "
                  f"C={d['覆盖度']} ⇒ {kind}")
            print_group_detail(groups, n, sc[n], d)

        # ---- 地板反事实：把 A1/A3/A7 的贡献归零（score→1，不动 state）✓✓
        cf_miss: List[str] = []
        cf_detail: Dict[str, Any] = {}
        for f in FLOOR_ROWS:
            sc2 = score_groups(groups, names, spec, zero_rows=(f["组"], f["req"]), mode=MODE)
            thr2, av2, det2 = judge(names, labels, sc2)
            m2 = [n for n, d in det2.items() if not d["一致"]]
            changed = []
            for n in miss:
                if n in det2:
                    if det2[n]["产品档"] != detail[n]["产品档"]:
                        changed.append((n, detail[n]["产品档"], det2[n]["产品档"]))
            print(f"    [地板反事实] 归零 {f['标签']}（{f['组']}·{f['req']}）："
                  f"上限 {av:.3f}→{av2:.3f}；失配 {len(miss)}→{len(m2)}"
                  f"；档位变化 {changed if changed else '无'}")
            cf_detail[f["标签"]] = {
                "上限前": av, "上限后": av2,
                "失配数前": len(miss), "失配数后": len(m2),
                "档位变化": changed,
                "失配后": {n: det2[n] for n in m2},
            }
            cf_miss = m2

        # ---- 地板治理情景（S1..S7）⇒ 「先治地板再动刻度」这条路是否通 ✓✓
        scen_detail: Dict[str, Any] = {}
        for s in SCENARIOS:
            zset = frozenset(s["行"])
            sc3 = score_groups(groups, names, spec, zero_set=zset, mode=MODE)
            thr3, av3, det3 = judge(names, labels, sc3)
            m3 = [n for n, d in det3.items() if not d["一致"]]
            up3 = [n for n in m3 if det3[n]["序差"] > 0]
            down3 = [n for n in m3 if det3[n]["序差"] < 0]
            changed3 = [(n, detail[n]["产品档"], det3[n]["产品档"])
                        for n in miss if n in det3
                        and det3[n]["产品档"] != detail[n]["产品档"]]
            print(f"    [情景 {s['名']}] 上限 {av:.3f}→{av3:.3f}；"
                  f"失配 {len(miss)}→{len(m3)}（假升 {len(up3)}/假杀 {len(down3)}）；"
                  f"档位变化 {changed3 if changed3 else '无'}")
            scen_detail[s["名"]] = {
                "上限前": av, "上限后": av3, "线后": thr3,
                "失配数前": len(miss), "失配数后": len(m3),
                "假升后": up3, "假杀后": down3,
                "档位变化": changed3,
                "失配后": {n: det3[n] for n in m3},
            }
        out_doc[name] = {
            "上限": av, "线": thr, "失配": {n: detail[n] for n in miss},
            "翻档": [{"组": f[0], "基线档": f[1], "变体档": f[2], "人工档": f[3],
                      "基线分": f[4], "变体分": f[5]} for f in flips],
            "地板反事实": cf_detail,
            "地板治理情景": scen_detail,
        }

    # ---- 结论汇总表：候选 × 地板治理情景 ⇒ 上限 / 失配 / 假升 ✓✓
    print("\n" + "=" * 110)
    print("=== 结论汇总表（单元格 = 上限 / 失配数(假升数)）===")
    print("=" * 110)
    header = ["候选", "S0(不治)"] + [s["名"].split(" ")[0] for s in SCENARIOS]
    print(" | ".join(f"{h:<22}" if i == 0 else f"{h:<18}"
                     for i, h in enumerate(header)))
    for cand in cands:
        cn = cand["名"]
        row = [f"{cn:<22}"]
        if cn == "现制（基线）":
            cells = [f"{base_av:.3f}/{len(miss_base)}"
                     f"({sum(1 for n in miss_base if base_detail[n]['序差'] > 0)})"]
            for s in SCENARIOS:
                b = base_scen[s["名"]]
                cells.append(f"{b['上限后']:.3f}/{b['失配数后']}"
                             f"({len(b['假升后'])})")
        else:
            d = out_doc.get(cn, {})
            sc_ = d.get("地板治理情景", {})
            cells = [f"{d.get('上限', 0):.3f}/{len(d.get('失配', {}))}"
                     f"({sum(1 for x in d.get('失配', {}).values() if x['序差'] > 0)})"]
            for s in SCENARIOS:
                b = sc_.get(s["名"], {})
                cells.append(f"{b.get('上限后', 0):.3f}/{b.get('失配数后', 0)}"
                             f"({len(b.get('假升后', []))})")
        print(" | ".join([f"{cn:<22}"] + cells))

    # ---- A1/A3/A7 现状直查（治理后是否仍在托分）✓✓
    print("\n" + "=" * 110)
    print("=== A1/A3/A7 治理后现状直查（判定逐位是否变化）===")
    print("=" * 110)
    reqs_rows = json.load(open(args.reqs, encoding="utf-8"))
    by_key = {(r.get("组"), r.get("req_code")): r for r in reqs_rows}
    for f in FLOOR_ROWS + UNTREATED_ROWS:
        r = by_key.get((f["组"], f["req"]))
        if r is None:
            print(f"  {f['标签']}: ⚠ 行不存在")
            continue
        print(f"  {f['标签']}: state={r.get('state')} s={r.get('score')} "
              f"level={r.get('level')} w={r.get('weight'):.4f} "
              f"锚={r.get('tag_name')} | {r.get('挂靠说明')}")
        out_doc.setdefault("地板现状", {})[f["标签"]] = {
            "state": r.get("state"), "s": r.get("score"),
            "level": r.get("level"), "锚": r.get("tag_name"),
            "挂靠说明": r.get("挂靠说明"),
            "简历": res_by_name.get(f["组"], {}).get("resume"),
        }

    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            json.dump(out_doc, fh, ensure_ascii=False, indent=1)
        print(f"\n落盘：{args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
