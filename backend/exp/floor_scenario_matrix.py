# -*- coding: utf-8 -*-
"""地板治理情景矩阵 —— 「治哪些蹭证」能把各刻度候选推到多高的可达上限 ✓✓。

**只读、零 chat 模型调用** ✓✓ —— 纯离线重算（读 post3 逐要求行 + 人工合并正本）。

## 它回答什么 ✓✓

派单问的是「**A1/A3/A7 这三条判定层地板是否仍在托分？治了能不能过 0.75？**」。
本脚本把「治」拆成**两种语义**（差别极大，必须分开读）✓✓：

- `outJ`（**诚实语义 / 生产可达**，默认）✓✓：
  该要求判成「简历未证明」⇒ **离开 J**（分母变小、覆盖度 C 也变）。
  这就是「把一条假证从简历里拿掉」在生产里真正会发生的事 ✓✓。
- `inJ`（**中间态代理 / 物理不可实现**）✓✓：
  只把 `score` 归到 1，**保留在 J、不动 state** ⇒ 覆盖度 C 不变。
  ⚠️ 它**系统性高估**「假证 ⇒ 降分」的效果：低分 must 行出 J 后会**抬高剩余 J 的均值**
  ⇒ 聚合分可能几乎不降 ⇒ **inJ 下的结论不可直接采信** ✓✓。
  例（现制 / 数据分析_04）：inJ 下 S_raw 49.49→39.54，outJ 下 49.49→**49.36** ✓✓。

## 蹭证行池 ✓✓

`POOL` 里除了治理批已判定的 A1/A3/A7/A5/A6/A2 残差之外，
还有**两条不在 A1–A9 清单里的词项地板** ✓✓：

- `T1/T2/T3` = 软件测试_05 的三条 must（R02/R05/R10）——
  设计简历「参与用户可用性**测试** 8 轮」喂饱 3 条 s=5 ✓✓；
- `PM5` = 产品经理_05 的 R01「开展 B 端 SaaS 产品需求分析」——
  测试开发简历「参与需求**评审**」喂 s=3 ✓✓。

## 用法 ✓✓

```bash
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/floor_scenario_matrix.py \
  --reqs "D:/tmp/aijm_caliber_zhilil_backup/post3/aijm_caliber_reqs.json" \
  --out  "D:/tmp/aijm_caliber_scale_post3/地板情景矩阵.json"
```

产物：`{现制, C γ=0.1, C γ=0.2, C γ=0.75} × {7 个修法组合} × {outJ, inJ}` 的
「上限 / 失配数 / 假升数 / 假杀数」矩阵 ✓✓。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any, Dict, List, Optional, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from anchor_metrics import load_labels  # noqa: E402
from gamma_rescan_audit import (  # noqa: E402
    _variant, judge, load_group_rows,
)
from scale_recal_experiment import recompute  # noqa: E402

#: 蹭证行池 ✓✓ —— 键 = 短名，值 = (组, req_code) ✓✓
POOL: Dict[str, Tuple[str, str]] = {
    "A1": ("软件测试_04_cross_03_java_brief", "R19"),
    "A3": ("数据分析_04_cross_14_operation", "R13"),
    "A7": ("后端开发_03_cross_19_test_in_dev", "R12"),
    "A5": ("后端开发_03_cross_19_test_in_dev", "R09"),
    "A6a": ("后端开发_03_cross_19_test_in_dev", "R01"),
    "A6b": ("后端开发_03_cross_19_test_in_dev", "R02"),
    "A2r6": ("UI-UX设计_04_cross_08_frontend2", "R06"),
    "A2r7": ("UI-UX设计_04_cross_08_frontend2", "R07"),
    "A2r8": ("UI-UX设计_04_cross_08_frontend2", "R08"),
    "T1": ("软件测试_05_cross_12_uiux", "R02"),
    "T2": ("软件测试_05_cross_12_uiux", "R05"),
    "T3": ("软件测试_05_cross_12_uiux", "R10"),
    "PM5": ("产品经理_05_cross_09_qa", "R01"),
}

#: 修法组合（按「能治的先后」排）✓✓
COMBOS: List[Tuple[str, List[str]]] = [
    ("不治", []),
    ("A1", ["A1"]),
    ("A1+A2r", ["A1", "A2r6", "A2r7", "A2r8"]),
    ("A1+A2r+T", ["A1", "A2r6", "A2r7", "A2r8", "T1", "T2", "T3"]),
    ("A1+A2r+T+A5", ["A1", "A2r6", "A2r7", "A2r8",
                      "T1", "T2", "T3", "A5", "A6a", "A6b"]),
    ("A1+A2r+T+A5+PM5", ["A1", "A2r6", "A2r7", "A2r8",
                          "T1", "T2", "T3", "A5", "A6a", "A6b", "PM5"]),
    ("全治12", ["A1", "A3", "A7", "A5", "A6a", "A6b",
                "A2r6", "A2r7", "A2r8", "T1", "T2", "T3"]),
]

#: 候选 ✓✓
CANDS: List[Tuple[str, Dict[str, Any]]] = [
    ("现制", _variant("现制")),
    ("C γ=0.1", _variant("C γ=0.1", gamma=0.1)),
    ("C γ=0.2", _variant("C γ=0.2", gamma=0.2)),
    ("C γ=0.75", _variant("C γ=0.75", gamma=0.75)),
]


def score(groups: Dict[str, List[Dict[str, Any]]],
          names: List[str], spec: Dict[str, Any],
          drop: List[str], mode: str
          ) -> Dict[str, Tuple[Optional[float], float]]:
    """重算各组分；`drop` 里的行按 `mode` 语义「治掉」✓✓。"""
    hit = {POOL[k] for k in drop}
    out: Dict[str, Tuple[Optional[float], float]] = {}
    for n in names:
        rows = groups[n]
        if hit:
            def _z(r: Dict[str, Any]) -> Dict[str, Any]:
                if (r.get("组"), r.get("req_code")) not in hit:
                    return r
                if mode == "outJ":
                    return {**r, "state": "简历未证明", "score": None}
                return {**r, "score": 1}
            rows = [_z(r) for r in rows]
        out[n] = recompute(rows, spec)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="地板治理情景矩阵（离线零调用）")
    ap.add_argument("--reqs", default=(
        "D:/tmp/aijm_caliber_zhilil_backup/post3/aijm_caliber_reqs.json"))
    ap.add_argument("--labels", default=os.path.join(
        HERE, "labels", "anchor50_human.json"))
    ap.add_argument("--manifest", default=os.path.join(
        HERE, "samples", "manifest_anchor50.json"))
    ap.add_argument("--out", default="", help="落盘 JSON 路径")
    args = ap.parse_args()

    labels = load_labels(args.labels)
    groups = load_group_rows(args.reqs)
    manifest = json.load(open(args.manifest, encoding="utf-8"))
    names = [i["name"] for i in manifest["inputs"]
             if i["name"] in labels and i["name"] in groups]
    if len(names) != 50:
        print(f"!! 50 组没凑齐（{len(names)}）⇒ 数据源不完整，停下。")
        return 2

    doc: Dict[str, Any] = {"模式": {}, "候选": {}}
    for mode in ("outJ", "inJ"):
        doc["模式"][mode] = (
            "诚实：判未证明⇒出J，覆盖度 C 也变" if mode == "outJ"
            else "中间态代理：score→1⇒留J，覆盖度 C 不变（物理不可实现）")
        print("\n" + "=" * 96)
        print(f"=== 反事实语义 = {mode}（{doc['模式'][mode]}）===")
        print("=" * 96)
        for cn, spec in CANDS:
            cells: List[str] = []
            for lbl, drop in COMBOS:
                sc = score(groups, names, spec, drop, mode)
                thr, ratio, det = judge(names, labels, sc)
                bad = {n: d for n, d in det.items() if not d["一致"]}
                up = sum(1 for d in bad.values() if d["序差"] > 0)
                dn = sum(1 for d in bad.values() if d["序差"] < 0)
                cells.append(f"{lbl}:{ratio:.3f}/{len(bad)}({up}/{dn})")
                doc["候选"].setdefault(cn, {}).setdefault(mode, {})[lbl] = {
                    "治": drop, "上限": ratio, "线": thr,
                    "失配": len(bad), "假升": up, "假杀": dn,
                    "假升组": sorted(n for n, d in bad.items() if d["序差"] > 0),
                    "假杀组": sorted(n for n, d in bad.items() if d["序差"] < 0),
                }
            print(f"  {cn:<10} " + " | ".join(cells))
        print("  （单元格 = 上限 / 失配数(假升数/假杀数)）")

    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False, indent=2)
        print(f"\n落盘：{args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
