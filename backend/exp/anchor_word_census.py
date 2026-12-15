# -*- coding: utf-8 -*-
"""**依据词全表普查**（只读）⇒ 修法 A「泛词表初版」的原料 ✓✓

## 它回答什么 ✓✓

「**所有**样本集里，靠 **name（字面能力名）挂靠**、且判了 **满足/部分满足** 的要求行，
它们各自的**挂靠依据词**是什么、各挂到了哪个标签、各多少行」⇒ ⇒
⇒ **泛词表初版**（签字页第 2 项）可以直接从这个全表里圈出来 ✓✓

## 口径（与实跑报告 §8.1/§8.2 **一字不改**）✓✓

* 样本：**基线臂**（`挂靠方式 = name` 的行）⇒ 不含 x1/x2/x3 ⇒ **单看基线，不受臂影响** ✓✓
* 取行：`挂靠方式 == "name"` **且** `state ∈ {满足, 部分满足}` ⇒ 与 §8.1 同一句 ✓✓
* 分类：**泛词 = 依据词 ≤ 2 字**（§8.2 的判法）⇒ **不换口径** ✓✓
  ⇒ 其余（> 2 字）标为「能力名候选」⇒ **要不要进黑名单由主理人逐行拍** ⇒ 本脚本**不替主理人拍** ✓✓

## ⚠️ 本脚本**只统计、不改任何行为** ✓✓

* 不写标签库、不写绑定表、不改判定层 ⇒ **生产逐位不变** ✓✓
* 产物是「给人签字的原料」⇒ **签字前不得进任何行为路径** ✓✓

## 用法 ✓✓

```bash
cd backend
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/anchor_word_census.py \
  --probe DW40="<绝对路径>/aijm_dw/off/aijm_caliber_reqs.json" \
  --probe 留出集="<绝对路径>/aijm_ab/off_holdout/aijm_caliber_reqs.json" \
  --out exp/holdout/anchor_word_census.json \
  --md-out docs/V3.2-挂靠层修法提案-泛词表初版-v0.md
```
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from collections import defaultdict
from typing import Any, Dict, List, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
if BACKEND not in sys.path:
    sys.path.insert(0, BACKEND)

#: §8.1 的取行口径（**一字不改**）✓✓
HIT_STATES = ("满足", "部分满足")
ANCHOR_METHOD = "name"

#: §8.2 的泛词判法（**一字不改**）：依据词 ≤ 2 字 ⇒ 泛词 ✓✓
GENERIC_MAX_LEN = 2

# ---------------------------------------------------------------- 人工初版判定（**待签字**）✓✓
#
# ⚠️ **这是人工判读，不是自动判定** ⇒ **未经主理人签字不得生效** ✓✓
# ⚠️ **口径要点**：「依据词 ≤ 2 字」**只是筛子，不是判据** ⇒
#   短词里既有**真错域**（数据→数据运营），也有**族对不该动**（活动→活动运营）⇒
#   ⇒ 真正的判据是「**挂靠到的标签族 与 要求自身语义 是否相交**」⇒ ⇒ **那就是修法 B** ✓✓
#
# 判定四档：
#   * `错域`        ⇒ 标签族与要求语义无关 ⇒ **建议进黑名单**（A 的清单就按这个筛）✓✓
#   * `需按域判`    ⇒ 同一依据词在不同 JD 上结论相反 ⇒ **只能靠 B 的相关性校验** ⇒ 不进人工清单 ✓✓
#   * `依据词无关`  ⇒ 依据词压根不在要求里（核心词子串巧合）⇒ 属**匹配器**问题 ⇒ B 也兜得住 ✓✓
#   * `族对`        ⇒ 挂靠正确 ⇒ **不许一刀切** ⇒ ⛔ 不进黑名单 ✓✓
REVIEW: Dict[str, Dict[str, str]] = {
    "数据": {"判定": "错域", "理由": "数仓/治理/资产/血缘/批量要求全部挂到「数据运营」（运营族）⇒ 候选的数仓能力压根不会被检索 ⇒ 原病根"},
    "运营": {"判定": "错域", "理由": "「开展用户分层运营/设计日常运营活动」挂到「运营设计」（UI/UX 设计族）⇒ 域完全不对"},
    "接口": {"判定": "错域", "理由": "「了解数据服务接口设计」挂到「接口测试」（软件测试族）⇒ 接口设计≠接口测试"},
    "需求": {"判定": "错域", "理由": "「支撑业务分析取数需求」挂到「需求管理」（IT 项目管理族）⇒ 业务需求≠需求管理"},
    "性能": {"判定": "需按域判", "理由": "「具备 SQL 查询性能优化能力」挂「性能测试」：对测试岗 JD 族对、对数仓/后端 JD 错域 ⇒ 同一词两种结论 ⇒ 靠 B 判"},
    "增长": {"判定": "需按域判", "理由": "「搭建用户增长核心指标体系」挂「增长运营」：对增长/分析 JD 族对、对数仓 JD 错域"},
    "用户": {"判定": "需按域判", "理由": "「搭建用户画像/用户分层」挂「用户运营」：对运营 JD 族对、对数仓/产品 JD 错域"},
    "并发": {"判定": "需按域判", "理由": "「具有高并发场景经验」挂「并发测试」：对测试岗族对、对后端 JD 错域"},
    "动效": {"判定": "依据词无关", "理由": "要求是「复盘活动效果」，却因「活动效果」里**子串含「动效」**而挂到「动效设计」（UI/UX）⇒ 匹配器问题"},
    "活动": {"判定": "族对", "理由": "「能独立设计运营活动」挂「活动运营」⇒ 族对 ⇒ ⛔ 短词判据会误伤"},
    "招聘": {"判定": "族对", "理由": "「推进关键岗位招聘交付」挂「招聘管理」⇒ 族对 ⇒ ⛔ 不动"},
    "大促": {"判定": "族对", "理由": "「具备大促保障经验」挂「大促营销」⇒ 族对 ⇒ ⛔ 不动"},
    "库存": {"判定": "族对", "理由": "「保障秒杀场景下的库存一致性」挂「库存管理」⇒ 族对 ⇒ ⛔ 不动"},
    "留存": {"判定": "族对", "理由": "「提升用户留存」挂「留存分析」⇒ 族对 ⇒ ⛔ 不动"},
    "复盘": {"判定": "族对", "理由": "「参与线上问题复盘」挂「复盘能力」⇒ 族对 ⇒ ⛔ 不动"},
    "效果": {"判定": "族对", "理由": "「评估增长策略效果」挂「效果营销」⇒ 族对 ⇒ ⛔ 不动"},
    "渠道": {"判定": "族对", "理由": "「复盘渠道数据」挂「渠道运营」⇒ 族对 ⇒ ⛔ 不动"},
}


def load_rows(path: str) -> List[Dict[str, Any]]:
    with open(path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, list):
        raise SystemExit(f"探针产物不是行列表：{path}")
    return data


def census(rows: List[Dict[str, Any]], sample: str) -> Dict[str, Any]:
    """一行 ⇒ 一次普查 ✓✓"""
    agg: Dict[Tuple[str, str, str], Dict[str, Any]] = {}
    total_rows = 0
    name_rows = 0
    hit_rows = 0
    groups: set = set()
    for r in rows:
        total_rows += 1
        groups.add(str(r.get("组") or ""))
        if str(r.get("挂靠方式") or "") != ANCHOR_METHOD:
            continue
        name_rows += 1
        if str(r.get("state") or "") not in HIT_STATES:
            continue
        hit_rows += 1
        word = str(r.get("挂靠依据") or "").strip()
        tag = str(r.get("tag_name") or "").strip()
        fam = str(r.get("tag_family") or "").strip()
        key = (word, tag, fam)
        rec = agg.get(key)
        if rec is None:
            rec = agg[key] = {
                "依据词": word, "标签": tag, "标签族": fam,
                "行数": 0, "组": set(), "例子": [],
                "类别": "泛词" if len(word) <= GENERIC_MAX_LEN else "能力名候选",
            }
        rec["行数"] += 1
        rec["组"].add(str(r.get("组") or ""))
        txt = str(r.get("text") or "").strip()
        if txt and txt not in rec["例子"] and len(rec["例子"]) < 3:
            rec["例子"].append(txt)

    out: List[Dict[str, Any]] = []
    for rec in agg.values():
        rev = REVIEW.get(rec["依据词"])
        out.append({
            "依据词": rec["依据词"], "标签": rec["标签"], "标签族": rec["标签族"],
            "类别": rec["类别"], "行数": rec["行数"], "组数": len(rec["组"]),
            "组": sorted(rec["组"]), "要求原文样例": rec["例子"],
            "人工初版判定": (rev or {}).get("判定", "族对"),
            "判读理由": (rev or {}).get(
                "理由",
                "§8.2 已定：能力名挂靠 ⇒ 挂靠正确 ⇒ **不许一刀切** ⇒ 不进黑名单"),
        })
    out.sort(key=lambda x: (-x["行数"], x["依据词"], x["标签"]))
    return {
        "样本集": sample,
        "总行数": total_rows,
        "组数": len({g for g in groups if g}),
        "name挂靠行数": name_rows,
        "取到行数（满足/部分满足）": hit_rows,
        "依据词条数": len(out),
        "泛词行数": sum(x["行数"] for x in out if x["类别"] == "泛词"),
        "能力名候选行数": sum(x["行数"] for x in out if x["类别"] == "能力名候选"),
        "明细": out,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="依据词全表普查（只读）")
    ap.add_argument("--probe", action="append", required=True,
                    help="样本集名=探针产物路径（可多次）")
    ap.add_argument("--out", default="exp/holdout/anchor_word_census.json")
    ap.add_argument("--md-out", default="")
    args = ap.parse_args()

    samples: List[Dict[str, Any]] = []
    for spec in args.probe:
        if "=" not in spec:
            raise SystemExit(f"--probe 格式应为「样本集名=路径」：{spec}")
        name, path = spec.split("=", 1)
        rows = load_rows(path)
        c = census(rows, name)
        c["产物"] = os.path.basename(path)
        samples.append(c)
        print(f"[普查] {name}: {c['取到行数（满足/部分满足）']} 行 · "
              f"依据词 {c['依据词条数']} 条 · 泛词 {c['泛词行数']} 行 · "
              f"能力名候选 {c['能力名候选行数']} 行")

    # 合并全表（跨样本集）
    merged: Dict[Tuple[str, str, str], Dict[str, Any]] = {}
    for c in samples:
        for row in c["明细"]:
            key = (row["依据词"], row["标签"], row["标签族"])
            rec = merged.get(key)
            if rec is None:
                rec = merged[key] = {
                    "依据词": row["依据词"], "标签": row["标签"], "标签族": row["标签族"],
                    "类别": row["类别"], "行数": 0, "组数": 0, "样本集": {},
                    "要求原文样例": [], "人工初版判定": row.get("人工初版判定", "未判读"),
                    "判读理由": row.get("判读理由", ""),
                }
            rec["行数"] += row["行数"]
            rec["组数"] += row["组数"]
            rec["样本集"][c["样本集"]] = row["行数"]
            for t in row.get("要求原文样例") or []:
                if t not in rec["要求原文样例"] and len(rec["要求原文样例"]) < 3:
                    rec["要求原文样例"].append(t)
    merged_rows = sorted(merged.values(), key=lambda x: (-x["行数"], x["依据词"], x["标签"]))

    doc = {
        "口径": {
            "取行": f"挂靠方式 == {ANCHOR_METHOD!r} 且 state ∈ {HIT_STATES}（= 实跑报告 §8.1）",
            "泛词判法": f"依据词 ≤ {GENERIC_MAX_LEN} 字（= 实跑报告 §8.2）",
            "样本": "**基线臂**（不含 x1/x2/x3）⇒ 单看基线 ⇒ 不受臂影响",
            "纪律": "**只统计、不改任何行为** ⇒ 产物是签字原料 ⇒ 签字前不得进行为路径",
        },
        "各样本集": samples,
        "全表": {
            "人工初版分桶": {
                "错域（建议进黑名单）": sum(x["行数"] for x in merged_rows if x.get("人工初版判定") == "错域"),
                "需按域判（靠修法 B）": sum(x["行数"] for x in merged_rows if x.get("人工初版判定") == "需按域判"),
                "依据词无关（匹配器）": sum(x["行数"] for x in merged_rows if x.get("人工初版判定") == "依据词无关"),
                "族对（不许动）": sum(x["行数"] for x in merged_rows if x.get("人工初版判定") == "族对"),
                "未判读": sum(x["行数"] for x in merged_rows if x.get("人工初版判定") == "未判读"),
            },
            "行数合计": sum(x["行数"] for x in merged_rows),
            "泛词行数": sum(x["行数"] for x in merged_rows if x["类别"] == "泛词"),
            "能力名候选行数": sum(x["行数"] for x in merged_rows if x["类别"] == "能力名候选"),
            "依据词条数": len(merged_rows),
            "明细": merged_rows,
        },
    }

    out = args.out if os.path.isabs(args.out) else os.path.join(BACKEND, args.out)
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=1)
    print(f"落盘：{out}")

    if args.md_out:
        md = args.md_out if os.path.isabs(args.md_out) else os.path.join(
            os.path.dirname(BACKEND), args.md_out)
        with open(md, "w", encoding="utf-8") as fh:
            fh.write(_markdown(doc))
        print(f"落盘：{md}")
    return 0


def _markdown(doc: Dict[str, Any]) -> str:
    lines: List[str] = []
    lines.append("# V3.2 · 挂靠层修法 A · **泛词表初版**（待签字）· v0")
    lines.append("")
    lines.append("> ⚠️ **本表是「原料」，不是已生效的黑名单** ⇒ 未经主理人签字，"
                 "**不得进任何行为路径** ⇒ 生产逐位不变 ✓✓")
    lines.append("> 口径与实跑报告 §8.1/§8.2 **一字不改**（取行：name 挂靠且判满足/部分满足；"
                 "泛词：依据词 ≤ 2 字）✓✓")
    lines.append("")
    lines.append("## 1. 各样本集规模")
    lines.append("")
    lines.append("| 样本集 | 组数 | name 挂靠行 | 取到行（满足/部分满足） | 依据词条数 | 泛词行 | 能力名候选行 |")
    lines.append("|---|---|---|---|---|---|---|")
    for c in doc["各样本集"]:
        lines.append(
            f"| {c['样本集']} | {c['组数']} | {c['name挂靠行数']} | "
            f"{c['取到行数（满足/部分满足）']} | {c['依据词条数']} | "
            f"{c['泛词行数']} | {c['能力名候选行数']} |")
    lines.append("")
    buckets = doc["全表"]["人工初版分桶"]
    lines.append("## 2. **人工初版判定**（⚠️ **待签字**，不是已生效的黑名单）")
    lines.append("")
    lines.append("> 判据不是「词长」⇒ 是「**挂靠到的标签族 与 要求自身语义 是否相交**」")
    lines.append("> ⇒ 「≤ 2 字」**只是筛子** ⇒ 短词里既有真错域、也有族对不该动的 ⇒ ⇒ **这正是修法 B** ✓✓")
    lines.append("")
    lines.append("| 分桶 | 行数 | 含义 |")
    lines.append("|---|---|---|")
    lines.append(f"| **错域**（建议进黑名单 ⇒ 修法 A 的清单） | **{buckets['错域（建议进黑名单）']}** | 标签族与要求语义无关 ⇒ 该治 |")
    lines.append(f"| **需按域判**（只能靠修法 B） | {buckets['需按域判（靠修法 B）']} | 同一依据词在不同 JD 上结论相反 ⇒ 人工词表治不了 |")
    lines.append(f"| **依据词无关**（匹配器问题） | {buckets['依据词无关（匹配器）']} | 依据词压根不在要求里（核心词子串巧合）⇒ B 也兜得住 |")
    lines.append(f"| **族对**（⛔ 不许动） | {buckets['族对（不许动）']} | 挂靠正确 ⇒ **「≤2 字」判据会误伤这些** ⚠️ |")
    lines.append(f"| 未判读 | {buckets['未判读']} | — |")
    lines.append("")
    lines.append("### 2.1 错域 ⇒ **建议进黑名单**（修法 A 的清单就按这张）")
    lines.append("")
    lines.append("| 依据词 | 标签 | 标签族 | 行数 | 分布 | 判读理由 |")
    lines.append("|---|---|---|---|---|---|")
    for row in doc["全表"]["明细"]:
        if row.get("人工初版判定") != "错域":
            continue
        dist = " · ".join(f"{k} {v}" for k, v in row["样本集"].items())
        lines.append(f"| {row['依据词']} | {row['标签']} | {row['标签族']} | "
                     f"{row['行数']} | {dist} | {row.get('判读理由','')} |")
    lines.append("")
    lines.append("### 2.2 需按域判 ⇒ **人工词表治不了 ⇒ 靠修法 B**")
    lines.append("")
    lines.append("| 依据词 | 标签 | 标签族 | 行数 | 分布 | 判读理由 |")
    lines.append("|---|---|---|---|---|---|")
    for row in doc["全表"]["明细"]:
        if row.get("人工初版判定") != "需按域判":
            continue
        dist = " · ".join(f"{k} {v}" for k, v in row["样本集"].items())
        lines.append(f"| {row['依据词']} | {row['标签']} | {row['标签族']} | "
                     f"{row['行数']} | {dist} | {row.get('判读理由','')} |")
    lines.append("")
    lines.append("### 2.3 ⛔ 族对 ⇒ **不许一刀切**（「≤ 2 字」判据会误伤这些）")
    lines.append("")
    lines.append("| 依据词 | 标签 | 标签族 | 行数 | 判读理由 |")
    lines.append("|---|---|---|---|---|")
    for row in doc["全表"]["明细"]:
        if row.get("人工初版判定") != "族对":
            continue
        lines.append(f"| {row['依据词']} | {row['标签']} | {row['标签族']} | "
                     f"{row['行数']} | {row.get('判读理由','')} |")
    lines.append("")
    lines.append("### 2.4 依据词无关（**匹配器问题**）")
    lines.append("")
    lines.append("| 依据词 | 标签 | 标签族 | 行数 | 要求原文样例 | 判读理由 |")
    lines.append("|---|---|---|---|---|---|")
    for row in doc["全表"]["明细"]:
        if row.get("人工初版判定") != "依据词无关":
            continue
        ex = "；".join(row.get("要求原文样例") or []) or "—"
        lines.append(f"| {row['依据词']} | {row['标签']} | {row['标签族']} | "
                     f"{row['行数']} | {ex} | {row.get('判读理由','')} |")
    lines.append("")
    lines.append("## 3. 能力名候选行（**挂靠正确、不能一刀切** · 全量）")
    lines.append("")
    lines.append("| 依据词 | 标签 | 标签族 | 行数 | 涉及组数 |")
    lines.append("|---|---|---|---|---|")
    for row in doc["全表"]["明细"]:
        if row["类别"] != "能力名候选":
            continue
        lines.append(f"| {row['依据词']} | {row['标签']} | {row['标签族']} | "
                     f"{row['行数']} | {row['组数']} |")
    lines.append("")
    lines.append("---")
    lines.append("")
    lines.append(f"⇒ 合计：取到 **{doc['全表']['行数合计']}** 行 · "
                 f"「≤2 字」筛出的泛词 **{doc['全表']['泛词行数']}** 行 · "
                 f"能力名候选 **{doc['全表']['能力名候选行数']}** 行 · "
                 f"依据词 **{doc['全表']['依据词条数']}** 条")
    lines.append("")
    lines.append(f"⇒ 其中**真错域**只 **{buckets['错域（建议进黑名单）']}** 行、"
                 f"**需按域判** {buckets['需按域判（靠修法 B）']} 行、"
                 f"**族对不该动** {buckets['族对（不许动）']} 行 ⇒ ⇒ **人工词表（A）只覆盖一部分** ⇒ ⇒ **B 才是主刀** ✓✓")
    lines.append("")
    return "\n".join(lines)


if __name__ == "__main__":
    raise SystemExit(main())
