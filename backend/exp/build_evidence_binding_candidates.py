# -*- coding: utf-8 -*-
"""抽证规则 · **绑定条目候选清单**（只读 · 供人工圈定）✓✓

## 它回答什么 ✓✓

判定层的**抽证机制已经有了**（`app/services/judging.py`）：
`requirement_semantics`（要求侧触发/排除）⇒ 绑定语义 ⇒
`evidence_carries_semantics`（证据侧子串）⇒ **不带该语义的证据不算数** ✓✓
⇒ ⇒ **靶子 A 的根因不是「缺机制」，是「缺绑定条目」** ✓✓
（留出_76 的「开展数据质量监控」「3年以上数仓或数据开发经验」
 都没绑定任何语义 ⇒ 别的能力的证据照样算数 ⇒ 假满足 ⇒ 假升 ✓✓）

⇒ ⇒ **本脚本把「该给哪些要求补什么绑定」变成一张可逐条圈的清单** ✓✓

## 口径纪律 ✓✓

* **只读**：不写库、不改产品代码、不改绑定表、不改标签 ✓✓
* **候选信号不自动生效** ⇒ 与波 1「信号重写草案」同款：**供起草人圈定** ✓✓
* ⚠️ **产物含产品侧数据（状态/分数/覆盖度）** ⇒ **不许发给标注员**（盲标红线）✓✓
* **按族批量绑定是净害**（β 卡实测：注入族 ⇒ 跨族毒挂 0→160）⇒
  ⇒ 清单**逐条**给建议，**不许一条语义批量套全族** ✓✓

## 用法 ✓✓

```bash
cd backend
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/build_evidence_binding_candidates.py \
  --reqs "<绝对路径>/aijm_caliber_reqs.json" \
  --out exp/packs/抽证绑定候选清单_v0.json \
  --md-out exp/packs/抽证绑定候选清单_v0.md
```
"""

from __future__ import annotations

import argparse
import io
import json
import os
import sys
from collections import Counter, defaultdict
from typing import Any, Dict, List, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, BACKEND)

from holdout_evidence_check_sim import (  # noqa: E402
    GENERIC_ANCHORS, domains_of, is_generic_anchor, is_wrong_domain,
)

#: **候选绑定语义**（人工拟的初稿 ⇒ **待圈定，不自动生效**）✓✓
#:
#: 每个条目：名称 / 触发信号（要求侧）/ 排除信号 / 证据侧信号 / 依据 ✓✓
BINDING_CANDIDATES: List[Dict[str, Any]] = [
    {
        "语义": "数仓开发语义",
        "触发信号": ["数仓", "数据仓库", "数据开发", "数仓分层", "分层模型",
                     "维度建模", "事实表", "主题域", "数据血缘", "离线调度",
                     "批处理", "批量数据处理", "数据湖", "实时数仓", "指标口径"],
        "排除信号": [],
        "证据侧信号": ["数仓", "数据仓库", "数据分层", "分层模型", "维度建模",
                       "事实表", "主题域", "数据血缘", "离线调度", "数据任务",
                       "ETL", "分区表", "UDF", "数据资产", "数据建模"],
        "依据": "留出_76：JD=数仓开发 / 简历=数据分析师 ⇒ 简历零证据却判满足 ⇒ "
                "证据侧必须是「数仓/建模/调度」这类区分性内容 ⇒ 看板/指标/漏斗不算数",
    },
    {
        "语义": "数据质量语义",
        "触发信号": ["数据质量", "质量监控", "数据血缘", "数据核对", "对账"],
        "排除信号": [],
        "证据侧信号": ["数据质量", "数据校验", "数据核对", "对账", "口径核对",
                       "血缘", "数据监控", "数据巡检", "质量报告"],
        "依据": "留出_76 R04「开展数据质量监控」挂到「数据运营」判满足 ⇒ "
                "证据侧须出现「质量/校验/对账/血缘」这类动作 ⇒ 看板/报表不算数",
    },
    {
        "语义": "批量处理语义",
        "触发信号": ["批量数据处理", "批处理", "离线任务", "调度"],
        "排除信号": [],
        "证据侧信号": ["批处理", "离线", "ETL", "调度", "数据任务", "定时任务",
                       "数据同步"],
        "依据": "留出_76 R13「具备批量数据处理经验」靠「数据」二字挂「数据运营」判满足 ⇒ "
                "证据侧须是离线/调度/ETL",
    },
    {
        "语义": "数据资产语义",
        "触发信号": ["数据资产", "可复用的数据资产", "数据服务", "数据集市"],
        "排除信号": [],
        "证据侧信号": ["数据资产", "数据服务", "数据集市", "指标平台", "数据产品",
                       "数据中台", "资产沉淀"],
        "依据": "留出_76 R07「沉淀可复用的数据资产」靠「数据」二字判满足 ⇒ "
                "证据侧须是资产/服务/集市这类沉淀物",
    },
]


def _pick_semantic(text: str) -> Optional[Dict[str, Any]]:
    """这条要求该绑哪个候选语义（按触发信号命中数）✓✓"""
    t = text or ""
    best = None
    best_n = 0
    for spec in BINDING_CANDIDATES:
        n = sum(1 for trig in spec["触发信号"] if trig in t)
        if n > best_n:
            best, best_n = spec, n
    return best


def main() -> int:
    ap = argparse.ArgumentParser(description="抽证绑定条目候选清单（只读）")
    ap.add_argument("--reqs", required=True, help="逐要求产物（绝对路径）")
    ap.add_argument("--out", default="exp/packs/抽证绑定候选清单_v0.json")
    ap.add_argument("--md-out", default="exp/packs/抽证绑定候选清单_v0.md")
    args = ap.parse_args()

    rows = json.load(io.open(args.reqs, encoding="utf-8"))
    # 只留「判了满足」的行 —— 绑定清单的靶子就是**假满足** ✓✓
    suspects: List[Dict[str, Any]] = []
    for r in rows:
        if r.get("state") != "满足":
            continue
        gen = is_generic_anchor(r)
        wd = is_wrong_domain(r)
        if not (gen or wd):
            continue
        spec = _pick_semantic(r.get("text") or "")
        suspects.append({
            "组": r.get("组"), "req_code": r.get("req_code"),
            "要求原文": r.get("text"), "层级": r.get("level"),
            "is_gate": bool(r.get("is_gate")),
            "挂靠方式": r.get("挂靠方式"), "挂靠依据": r.get("挂靠依据"),
            "能力标签": r.get("tag_name"), "标签族": r.get("tag_family"),
            "词表信号": r.get("tag_signals") or [],
            "泛词name挂靠": gen, "错域挂靠": wd,
            "错域说明": wd or "",
            "要求域关键词": domains_of(r.get("text") or ""),
            "建议绑定语义": (spec or {}).get("语义"),
            "建议触发信号": (spec or {}).get("触发信号", [])[:8],
            "建议证据侧信号": (spec or {}).get("证据侧信号", []),
            "建议依据": (spec or {}).get("依据"),
            "圈定": "",           # ← 主理人/我在这里填「绑 / 不绑 / 改信号」✓✓
            "圈定理由": "",
        })

    # 按要求原文归并 ⇒ 同一句要求在多组出现只列一次 ✓✓
    merged: Dict[str, Dict[str, Any]] = {}
    for s in suspects:
        key = s["要求原文"]
        if key not in merged:
            merged[key] = dict(s)
            merged[key]["出现组"] = []
            merged[key]["出现次数"] = 0
            merged[key]["含门槛行"] = False
            merged[key]["层级集合"] = set()
        m = merged[key]
        m["出现组"].append(s["组"])
        m["出现次数"] += 1
        m["含门槛行"] = m["含门槛行"] or s["is_gate"]
        m["层级集合"].add(s["层级"])

    items = []
    for key, m in sorted(merged.items(), key=lambda kv: (-kv[1]["出现次数"], kv[0])):
        m["出现组"] = sorted(set(m["出现组"]))
        m["层级集合"] = sorted(x for x in m["层级集合"] if x)
        items.append(m)

    # 统计 ✓✓
    stat = {
        "判满足且可疑行数": len(suspects),
        "涉及组数": len({s["组"] for s in suspects}),
        "归并后要求条数": len(items),
        "含门槛行的要求条数": sum(1 for m in items if m["含门槛行"]),
        "按建议语义": dict(Counter(m["建议绑定语义"] for m in items)),
        "按标签": dict(Counter(m["能力标签"] for m in items).most_common(15)),
        "按挂靠依据": dict(Counter(m["挂靠依据"] for m in items).most_common(15)),
    }

    out = {
        "口径": {
            # ⚠️ **不记绝对路径** ⇒ 仓库卫生测试会拦（写死的本机路径 ⇒ CI 上没有那个目录）✓✓
            "输入文件名": os.path.basename(args.reqs),
            "筛选": "state == 满足 且（泛词 name 挂靠 或 错域挂靠）",
            "注意": "产物含产品侧数据 ⇒ 不许发给标注员（盲标红线）",
            "注意2": "候选信号**不自动生效** ⇒ 供逐条圈定（β 卡教训：按族批量绑定是净害）",
            "泛词白名单条数": len(GENERIC_ANCHORS),
        },
        "统计": stat,
        "候选绑定语义": BINDING_CANDIDATES,
        "要求清单": items,
    }
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with io.open(args.out, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)

    # ---- md ✓✓
    lines = ["# 抽证绑定候选清单 v0（**待圈定 · 不自动生效**）✓✓", "",
             "> ⚠️ **含产品侧数据（状态/分数/覆盖度）⇒ 不许发给标注员**（盲标红线）✓✓",
             "> ⚠️ **候选信号不自动生效** ⇒ 逐条圈定；**按族批量绑定是净害**（β 卡实测）✓✓",
             "",
             "## 统计 ✓✓", "", "| 项 | 数 |", "|---|---|",
             f"| 判满足且可疑行 | {stat['判满足且可疑行数']} |",
             f"| 涉及组 | {stat['涉及组数']} |",
             f"| 归并后要求条数 | {stat['归并后要求条数']} |",
             f"| 其中含门槛行 | {stat['含门槛行的要求条数']} |",
             "", "**按建议语义**：" + "、".join(f"{k}（{v}）" for k, v in stat["按建议语义"].items() if k),
             "",
             "## 候选绑定语义（人工初稿）✓✓", "",
             "| 语义 | 触发信号（要求侧） | 证据侧信号 | 依据 |", "|---|---|---|---|"]
    for s in BINDING_CANDIDATES:
        lines.append(f"| **{s['语义']}** | {'、'.join(s['触发信号'][:8])}… | "
                     f"{'、'.join(s['证据侧信号'][:8])}… | {s['依据']} |")
    lines += ["", "## 要求清单（逐条圈「绑 / 不绑 / 改信号」）✓✓", "",
              "| # | 要求原文 | 层级 | 门槛 | 出现组数 | 挂靠 | 能力标签 | 建议语义 | 圈定 | 理由 |",
              "|---|---|---|---|---|---|---|---|---|---|"]
    for i, m in enumerate(items, 1):
        lines.append(f"| {i} | {m['要求原文']} | {'/'.join(m['层级集合'])} | "
                     f"{'🔴 是' if m['含门槛行'] else '—'} | {m['出现次数']} | "
                     f"{m['挂靠方式']}·{m['挂靠依据']} | {m['能力标签']}（{m['标签族']}） | "
                     f"{m['建议绑定语义'] or '—'} | {m['圈定']} | {m['圈定理由']} |")
    with io.open(args.md_out, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")

    print(f"[统计] 判满足且可疑 {stat['判满足且可疑行数']} 行 / {stat['涉及组数']} 组 ⇒ "
          f"归并 {stat['归并后要求条数']} 条要求（其中门槛行 {stat['含门槛行的要求条数']} 条）")
    print(f"落盘：{args.out}")
    print(f"落盘：{args.md_out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
