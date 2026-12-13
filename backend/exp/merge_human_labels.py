#!/usr/bin/env python
"""合并两份人工盲标（anchor50_human_r1/r2.json）为门槛 1 正本人工标注。

规则（控制器 2026-12-13，主理人可逐行推翻后重跑）：
  1. 共识行（两份 band 相同，46 条）：档位取共识；把握取两份中较高（独立一致 ⇒ 更有信心）；
     理由取人1 原文；见过产品分 = 双方 OR。
  2. 分歧行（4 条，全部相邻档距）：按 JD 原文证据裁决，裁决值与理由写在
     ADJUDICATIONS（来源标注「裁决」+ 证据句）。

输出：
  - docs/V3.2-门槛1-标注结果-合并.md（文件2 同构表格 + 合并说明）
  - exp/labels/anchor50_human.json（正本 JSON，喂 anchor_metrics 的约定名）

用法： cd backend && PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/merge_human_labels.py
"""
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))  # backend/exp → 仓库根
DOCS = os.path.join(ROOT, "docs")

# 分歧裁决（证据 = 对应组 JD 原文，见 docs/V3.2-门槛1-标注包.md §4）
ADJUDICATIONS = {
    "电商后端_02_same_01_java_basic": {
        "band": "一般",
        "why": "裁决取人1：JD 任职要求第 2 条「必须熟练掌握 Java、JVM 调优与 Spring 生态」为 MUST 项，"
               "工作内容第 4 条「主导 Kafka 接入」——两条均缺证（双方共识），按四档定义「核心栈逐条被证明」不成立；"
               "6 年经验与订单/MySQL/Redis 证据保住「一般」不落「不匹配」。",
    },
    "电商后端_03_cross_11_java_infra": {
        "band": "良好",
        "why": "裁决取人1：同 JD 的 MUST 项「JVM 调优」未体现（人1 明确、人2 未提）；但 8 年经验 + 工作内容四条"
               "（订单架构/分库分表/Redis 秒杀/Kafka）与大促容量规划全部命中 ⇒ 高于「一般」、因 MUST 缺证不到「优秀」。",
    },
    "数据分析_02_same_07_data2": {
        "band": "良好",
        "why": "裁决取人1：JD 任职要求明列「复杂多表关联查询与窗口函数分析」，人1 核出窗口函数与统计建模深度未展示"
               "——优秀档要求「核心栈逐条被证明」，明列项缺证 ⇒ 良好；指标体系/漏斗/A-B/分层四项量化与统计本科保住「良好」。",
    },
    "市场营销_03_cross_12_uiux": {
        "band": "一般",
        "why": "裁决取人1：JD 岗位职责第 3 条「与设计、运营协同产出传播物料」与简历的营销活动页设计及转化率提升"
               "存在真实职责交集（非零交集）；但 3 年市场营销经验门槛按岗位经历不满足、投放与营销策略核心缺证 ⇒ "
               "按四档定义「有相关背景但核心要求缺证明显」=「一般」；「不匹配」要求岗位族完全对不上或门槛明显不满足，此处不成立。",
    },
}


def main() -> int:
    r1 = json.load(io.open(os.path.join(HERE, "labels", "anchor50_human_r1.json"), encoding="utf-8"))
    r2 = json.load(io.open(os.path.join(HERE, "labels", "anchor50_human_r2.json"), encoding="utf-8"))
    l1 = {l["name"]: l for l in r1["labels"]}
    l2 = {l["name"]: l for l in r2["labels"]}
    names = [l["name"] for l in r1["labels"]]
    conf_rank = {"low": 0, "medium": 1, "high": 2}

    merged, adjudicated, consensus = [], [], []
    for name in names:
        a, b = l1[name], l2[name]
        seen = a["seen_score"] or b["seen_score"]
        if a["band"] == b["band"]:
            conf = max((a["confidence"], b["confidence"]), key=lambda c: conf_rank[c])
            merged.append({"name": name, "band": a["band"], "level": a["level"],
                           "confidence": conf, "seen_score": seen, "why": a["why"]})
            consensus.append(name)
        else:
            adj = ADJUDICATIONS.get(name)
            if adj is None:
                print(f"FAIL: 分歧行 {name} 没有裁决条目")
                return 2
            merged.append({"name": name, "band": adj["band"],
                           "level": {"优秀": 3, "良好": 2, "一般": 1, "不匹配": 0}[adj["band"]],
                           "confidence": "high", "seen_score": seen,
                           "why": adj["why"]})
            adjudicated.append((name, a["band"], b["band"], adj["band"]))

    doc = {
        "说明": "门槛 1 正本人工标注 = 两份独立盲标（R1/R2）合并：46 条共识 + 4 条相邻档分歧按 JD 原文证据裁决"
                "（裁决条目见 exp/merge_human_labels.py ADJUDICATIONS，主理人可逐行推翻后重跑本脚本）。",
        "标注者": "主理人（双人盲标 R1/R2 合并 + 4 行 JD 证据裁决）",
        "标注来源": ["anchor50_human_r1.json", "anchor50_human_r2.json"],
        "labels": merged,
    }
    out_json = os.path.join(HERE, "labels", "anchor50_human.json")
    with io.open(out_json, "w", encoding="utf-8", newline="\n") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
        f.write("\n")

    L = ["# 门槛 1 · 人工标注结果（合并版 · 文件2）", "",
         "> 合并规则：两份独立盲标 46 条共识直接合并；4 条相邻档分歧按 **JD 原文证据**裁决（裁决理由在本表理由列，",
         "> 主理人可逐行推翻，改 `exp/merge_human_labels.py` 的 ADJUDICATIONS 后重跑即可再生成）。", "",
         "| 组名 | 档位 | 把握 | 见过产品分 | 一句话理由 |", "|---|---|---|---|---|"]
    for m in merged:
        src = "共识" if m["name"] in consensus else "裁决"
        L.append(f"| {m['name']} | {m['band']} | {m['confidence']} | "
                 f"{'true' if m['seen_score'] else 'false'} | 【{src}】{m['why']} |")
    out_md = os.path.join(DOCS, "V3.2-门槛1-标注结果-合并.md")
    with io.open(out_md, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(L) + "\n")

    print(f"consensus={len(consensus)} adjudicated={len(adjudicated)}")
    for name, b1, b2, fin in adjudicated:
        print(f"  {name}: 人1={b1} 人2={b2} → 裁决={fin}")
    print(f"wrote {out_md}")
    print(f"wrote {out_json}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
