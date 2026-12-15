# -*- coding: utf-8 -*-
"""留出集 · **抽证规则（证据存在性校验）候选 · 离线模拟**（只读）✓✓

## 它回答什么 ✓✓

诊断链已经确证 **靶子 A** ✓✓：

* 留出_76（JD = 数仓开发 / 简历 = 数据分析师）**三条 must 全靠 `name` 字面挂靠判「满足」5 分**：
  「3年以上数仓或数据开发经验」「开展数据质量监控」「沉淀可复用的数据资产」
  ⇒ 全都挂到 **「数据运营」（运营族）** ⇒ **简历零证据** ✓✓
* 更狠的是 **R19 是门槛项**（`is_gate=True`）⇒ **三态门槛「不可投」根本没触发** ⇒
  ⇒ 「不匹配」档被直接拉走 ⇒ ⇒ **假升的根** ✓✓

⇒ ⇒ **本脚本不写产品代码、不改判据、不改标签** ⇒ 只做一件事：
⇒ ⇒ **把候选抽证规则套到逐要求产物上，看它能把假升修掉多少、会不会真伤** ✓✓

## 三条候选规则 ✓✓

| 规则 | 口径 | 改动 |
|---|---|---|
| **R1 · 泛词身份项** | `挂靠方式 == "name"` 且 `挂靠依据` ∈ **泛词白名单**（无区分性） ⇒ **身份项不给** | 满足(5)→部分满足(2)；部分满足(2)→未证明(None) |
| **R2 · 错域挂靠** | 要求原文含**域关键词** ⇒ 域集合 D；所挂标签的 `tag_family` ∉ ∪allowed(d) ⇒ **挂靠整条无效** | 满足/部分满足 → 未证明(None)（含 gate_state） |
| **R3 · R1 ∧ R2** | 两条都中（最窄 ⇒ 最保守） | 同 R2 |

## 口径纪律 ✓✓

* **先对账再模拟**：不套规则的基线必须与冻结件**逐位相同**（S/C 差 > 1e-6 ⇒ 硬停）✓✓
* **只读**：不写库、不改产品代码、不改判据阈值、不改标签 ✓✓
* 模拟是**行级近似**：产物里没有「命中了几条信号」的明细 ⇒
  ⇒ 规则只能**按行降级**，不能重算命中数 ⇒ ⇒ **结论只作方向性判断，不作上线依据** ✓✓
* **真伤必须报告**：人工高档被降档 = 真伤 ⇒ 不许只报好看的那半边 ✓✓

## 用法 ✓✓

```bash
cd backend
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/holdout_evidence_check_sim.py \
  --reqs "<绝对路径>/aijm_caliber_reqs.json" \
  --labels exp/labels/holdout81_blind.json \
  --freeze-file exp/holdout/holdout81_product_scores_final.json \
  --out exp/holdout/holdout81_evidence_check_sim.json
```
"""

from __future__ import annotations

import argparse
import io
import json
import os
import sys
from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, BACKEND)

import holdout_eval as H  # noqa: E402
from scale_recal_experiment import load_group_rows, recompute  # noqa: E402

BAND_LEVEL = {"优秀": 3, "良好": 2, "一般": 1, "不匹配": 0}

#: **定稿格**（六件 · γ=0 · 现制贡献曲线）✓✓ —— 与 `holdout_misband_attribution.py` 同款 ✓✓
FINAL_SPEC = {
    "name": "定稿格（六件 · γ=0 · 现制贡献曲线）",
    "k1": 1.0, "k2": 1.0, "wmode": "linear",
    "c4": 0.75, "c3": 0.50, "c2": 0.25, "c1": 0.00,
    "s1_excl": False, "gamma": 0.0,
}

#: **定稿档位线**（与 `app/core/band_lines.py::PAIRED_BAND_LINES['coverage_product']` 对账一致）✓✓
THR = {"优秀": 35.818182, "良好": 26.520637, "一般": 9.029742, "不匹配": 0.0}
COVERAGE_FLOOR = 0.40

# ---------------------------------------------------------------- 泛词白名单 ✓✓
#
# 「有区分性」= 出现这个词就基本能判出这条要求属于哪个技术域 ✓✓
# 「无区分性」= 几乎每份 JD / 每份简历都有的通用词 ⇒ 拿它当挂靠依据 = 没挂 ✓✓
GENERIC_ANCHORS = {
    # 数据/系统/业务类通用词
    "数据", "业务", "系统", "服务", "平台", "技术", "质量", "性能", "模型",
    "需求", "指标", "分析", "管理", "设计", "架构", "接口", "开发", "使用",
    "熟悉", "掌握", "建设", "优化", "提升", "支持", "能力", "经验", "任务",
    "报表", "资产", "用户", "项目", "测试", "运营", "问题", "流程", "功能",
    "方案", "策略", "机制", "规范", "标准", "体系", "环境", "版本", "配置",
}


# ---------------------------------------------------------------- 域关键词 → 允许族 ✓✓
#
# **域关键词 ⇒ 这条要求属于哪个域**（要求原文里出现即判定）✓✓
# **允许族** = 该域的能力标签**允许落在哪些族**（词表里同一能力可能分在两族 ⇒ 都放行）✓✓
#
# ⚠️ 这张表是**人工口径** ⇒ **必须由主理人逐行审** ⇒ 本脚本只做「按现表算规模」✓✓
DOMAIN_RULES: List[Tuple[Tuple[str, ...], frozenset]] = [
    # 数仓 / 数据开发
    (("数仓", "数据仓库", "分层模型", "维度建模", "事实表", "主题域",
      "数据血缘", "数据质量", "离线调度", "批处理", "hive", "spark",
      "flink", "数据湖", "实时数仓"), frozenset({"数据分析", "后端开发"})),
    # 后端 / 服务端
    (("java", "spring", "node.js", "nodejs", "微服务", "高并发", "分库分表",
      "服务端", "restful", "golang", "go语言", "c++", "php", ".net"),
     frozenset({"后端开发", "运维开发"})),
    # 前端 / 客户端
    (("vue", "react", "angular", "小程序", "移动端", "跨端", "android",
      "ios", "h5"), frozenset({"前端开发", "移动开发"})),
    # 测试
    (("pytest", "selenium", "jmeter", "自动化测试", "测试框架", "单元测试",
      "接口测试", "压测", "质量保障"), frozenset({"软件测试", "测试开发"})),
    # 数据分析 / 增长
    (("a/b", "ab实验", "ab测试", "增长", "漏斗", "指标体系", "数据分析",
      "数据分析师", "留存", "拉新", "转化率", "用户画像"),
     frozenset({"数据分析", "运营", "IT项目管理", "产品经理"})),
    # 产品
    (("prd", "需求文档", "需求调研", "用户研究", "竞品", "产品规划",
      "产品经理", "b端"), frozenset({"IT项目管理", "产品经理", "运营"})),
    # 运营
    (("活动策划", "社群", "会员", "私域", "内容运营", "投放"),
     frozenset({"运营", "产品经理", "数据分析"})),
    # 人力资源
    (("招聘", "绩效", "胜任力", "人力", "薪酬", "员工关系"),
     frozenset({"人力资源"})),
    # 算法
    (("推荐算法", "机器学习", "模型训练", "特征工程", "深度学习", "nlp",
      "大模型", "llm"), frozenset({"算法", "数据分析", "人工智能"})),
]


def domains_of(text: str) -> List[str]:
    """这条要求原文命中哪些域 ✓✓"""
    t = (text or "").lower()
    hit = []
    for kws, _ in DOMAIN_RULES:
        if any(k in t for k in kws):
            hit.append(kws[0])
    return hit


def allowed_families(domains: List[str]) -> frozenset:
    out: set = set()
    for kws, fams in DOMAIN_RULES:
        if kws[0] in domains:
            out |= fams
    return frozenset(out)


def is_wrong_domain(row: Dict[str, Any]) -> Optional[str]:
    """这条要求是不是**挂错族** ⇒ 返回错域说明（不是则 None）✓✓"""
    doms = domains_of(row.get("text") or "")
    if not doms:
        return None
    fam = row.get("tag_family")
    if not fam:
        return None
    allowed = allowed_families(doms)
    if fam in allowed:
        return None
    return f"{'/'.join(doms)}→{fam}"


def is_generic_anchor(row: Dict[str, Any]) -> bool:
    """挂靠方式是不是「name」且依据是泛词 ✓✓"""
    if (row.get("挂靠方式") or "") != "name":
        return False
    basis = (row.get("挂靠依据") or "").strip().lower()
    return bool(basis) and basis in GENERIC_ANCHORS


# ---------------------------------------------------------------- 行级降级 ✓✓

def _demote(row: Dict[str, Any], to_unproven: bool) -> bool:
    """把一行降级 ⇒ 返回是否真的改了 ✓✓

    * `to_unproven=False` ⇒ **只摘身份项**：满足(5)→部分满足(2)；
      部分满足(2)→未证明(None)（命中数少 1 的近似）✓✓
    * `to_unproven=True` ⇒ **整条挂靠无效**：满足/部分满足 → 未证明(None) ✓✓
    """
    st = row.get("state")
    sc = row.get("score")
    changed = False
    if to_unproven:
        if st in ("满足", "部分满足"):
            row["state"] = "简历未证明"
            row["score"] = None
            changed = True
        if row.get("is_gate") and (row.get("gate_state") or "") == "通过":
            row["gate_state"] = "未证明"
            changed = True
        return changed
    if st == "满足" and sc == 5:
        row["state"] = "部分满足"
        row["score"] = 2
        changed = True
    elif st == "部分满足" and sc == 2:
        row["state"] = "简历未证明"
        row["score"] = None
        changed = True
    if changed and row.get("is_gate") and (row.get("gate_state") or "") == "通过":
        # 降级后门槛不再「通过」⇒ 三态兜底生效（不可投 / 不出分）✓✓
        row["gate_state"] = "未证明"
    return changed


def apply_rule(rows: List[Dict[str, Any]], rule: str) -> Tuple[int, List[Dict[str, Any]]]:
    """按规则降级 ⇒ 返回 (改了几行, 改动的行) ✓✓"""
    changed: List[Dict[str, Any]] = []
    for r in rows:
        hit = False
        to_unproven = False
        if rule in ("R2", "R3"):
            wd = is_wrong_domain(r)
            if wd:
                hit = True
                to_unproven = True
        if rule in ("R1", "R3"):
            if is_generic_anchor(r):
                hit = True
                to_unproven = to_unproven or (rule == "R3")
        if rule in ("R4", "R5"):
            # **收紧版**：泛词 name 挂靠 **且** 要求原文自己能定域
            # ⇒ 只有「挂到了别的域」的泛词挂靠才降级 ✓✓
            if is_generic_anchor(r) and domains_of(r.get("text") or ""):
                hit = True
                to_unproven = (rule == "R5")
        if hit and _demote(r, to_unproven):
            changed.append({"组": r.get("组"), "req_code": r.get("req_code"),
                            "text": r.get("text"), "level": r.get("level"),
                            "is_gate": bool(r.get("is_gate")),
                            "挂靠方式": r.get("挂靠方式"),
                            "挂靠依据": r.get("挂靠依据"),
                            "tag_name": r.get("tag_name"),
                            "tag_family": r.get("tag_family"),
                            "原状态": r.get("原状态"), "新状态": r.get("state")})
    return len(changed), changed


# ---------------------------------------------------------------- 档位 / 指标 ✓✓

def band_of(s: Optional[float], c: float) -> str:
    if c < COVERAGE_FLOOR:
        return "不匹配"
    if s is None:
        return "不匹配"
    if s >= THR["优秀"]:
        return "优秀"
    if s >= THR["良好"]:
        return "良好"
    if s >= THR["一般"]:
        return "一般"
    return "不匹配"


def layer_of(c: float) -> str:
    return "A" if c >= 0.60 else ("B" if c >= 0.40 else "C")


def score_groups(groups: Dict[str, List[Dict[str, Any]]]) -> Dict[str, Dict[str, Any]]:
    out: Dict[str, Dict[str, Any]] = {}
    for name, rows in groups.items():
        s, c = recompute(rows, FINAL_SPEC)
        if s is None:
            out[name] = {"S": None, "C": c, "band": band_of(s, c)}
        else:
            out[name] = {"S": s, "C": c, "band": band_of(s, c)}
    return out


def metrics(scored: Dict[str, Dict[str, Any]],
            labels: Dict[str, Any]) -> Dict[str, Any]:
    """按层算一致率 / 假升 / 假杀 ✓✓"""
    per_layer: Dict[str, Dict[str, Any]] = defaultdict(
        lambda: {"组数": 0, "一致": 0, "假升": 0, "假杀": 0, "假升组": [], "假杀组": []})
    tot = {"组数": 0, "一致": 0, "假升": 0, "假杀": 0}
    for name, sc in scored.items():
        lab = labels.get(name)
        if not lab or not lab.get("band"):
            continue
        hb = lab["band"]
        pb = sc["band"]
        lay = layer_of(sc["C"])
        d = BAND_LEVEL[pb] - BAND_LEVEL[hb]
        for m in (per_layer[lay], tot):
            m["组数"] += 1
            if d == 0:
                m["一致"] += 1
            elif d > 0:
                m["假升"] += 1
                if m is per_layer[lay]:
                    m["假升组"].append(name)
            else:
                m["假杀"] += 1
                if m is per_layer[lay]:
                    m["假杀组"].append(name)
    for m in list(per_layer.values()) + [tot]:
        m["一致率"] = round(m["一致"] / m["组数"], 4) if m["组数"] else None
    return {"分层": dict(per_layer), "全体": tot}


def main() -> int:
    ap = argparse.ArgumentParser(description="抽证规则候选 · 离线模拟（只读）")
    ap.add_argument("--reqs", required=True, help="逐要求产物（绝对路径）")
    ap.add_argument("--labels", default="exp/labels/holdout81_blind.json")
    ap.add_argument("--freeze-file", default="exp/holdout/holdout81_product_scores_final.json")
    ap.add_argument("--out", default="exp/holdout/holdout81_evidence_check_sim.json")
    args = ap.parse_args()

    groups = load_group_rows(args.reqs)
    frozen = json.load(io.open(args.freeze_file, encoding="utf-8"))
    labels = H.load_labels(args.labels)
    prod = {r["name"]: r for r in frozen["产品侧"]}
    groups = {k: v for k, v in groups.items() if k in prod}

    # ---- ① 对账：基线必须与冻结件逐位相同 ✓✓
    base = score_groups({k: [dict(r) for r in v] for k, v in groups.items()})
    bad = []
    for name, sc in base.items():
        f = prod[name]
        if abs((sc["S"] or 0) - (f.get("定稿分") or 0)) > 1e-6 or \
           abs(sc["C"] - (f.get("定稿覆盖度") or 0)) > 1e-6:
            bad.append(f"{name}: 基线 S={sc['S']:.6f}/C={sc['C']:.6f} vs 冻结 "
                       f"S={f.get('定稿分')}/C={f.get('定稿覆盖度')}")
    if bad:
        raise SystemExit("!! 对账失败 ⇒ 硬停：\n   " + "\n   ".join(bad[:10]))
    print(f"[对账] 基线与冻结件逐位相同（{len(base)} 组）✓✓")

    # ---- ② 基线指标 ✓✓
    base_m = metrics(base, labels)
    print(f"[基线] 全体一致率 {base_m['全体']['一致率']} · "
          f"层A {base_m['分层'].get('A', {}).get('一致率')} · "
          f"层B {base_m['分层'].get('B', {}).get('一致率')} · "
          f"层C {base_m['分层'].get('C', {}).get('一致率')}")

    # ---- ③ 三条规则逐一模拟 ✓✓
    results: Dict[str, Any] = {}
    for rule in ("R1", "R2", "R3", "R4", "R5"):
        g2 = {k: [dict(r) for r in v] for k, v in groups.items()}
        flat = []
        for rows in g2.values():
            for r in rows:
                r["原状态"] = r.get("state")
                flat.append(r)
        n_changed, changed = apply_rule(flat, rule)
        sc2 = score_groups(g2)
        m2 = metrics(sc2, labels)
        # 与基线不同的组
        flipped = []
        for name in base:
            if base[name]["band"] != sc2[name]["band"]:
                flipped.append({"组": name, "基线档": base[name]["band"],
                                "新档": sc2[name]["band"],
                                "人工档": (labels.get(name) or {}).get("band"),
                                "基线分": round(base[name]["S"] or 0, 3),
                                "新分": round(sc2[name]["S"] or 0, 3),
                                "基线覆盖": round(base[name]["C"], 4),
                                "新覆盖": round(sc2[name]["C"], 4)})
        groups_hit = sorted({c["组"] for c in changed})
        results[rule] = {
            "改动行数": n_changed,
            "改动组数": len(groups_hit),
            "改动组": groups_hit,
            "档位翻转": flipped,
            "指标": m2,
            "与基线比": {
                "全体一致率": [base_m["全体"]["一致率"], m2["全体"]["一致率"]],
                "全体假升": [base_m["全体"]["假升"], m2["全体"]["假升"]],
                "全体假杀": [base_m["全体"]["假杀"], m2["全体"]["假杀"]],
                "层A一致率": [base_m["分层"].get("A", {}).get("一致率"),
                              m2["分层"].get("A", {}).get("一致率")],
                "层A假升": [base_m["分层"].get("A", {}).get("假升"),
                            m2["分层"].get("A", {}).get("假升")],
                "层B一致率": [base_m["分层"].get("B", {}).get("一致率"),
                              m2["分层"].get("B", {}).get("一致率")],
                "层B假升": [base_m["分层"].get("B", {}).get("假升"),
                            m2["分层"].get("B", {}).get("假升")],
                "层B假杀": [base_m["分层"].get("B", {}).get("假杀"),
                            m2["分层"].get("B", {}).get("假杀")],
                "层C一致率": [base_m["分层"].get("C", {}).get("一致率"),
                              m2["分层"].get("C", {}).get("一致率")],
                "层C假杀": [base_m["分层"].get("C", {}).get("假杀"),
                            m2["分层"].get("C", {}).get("假杀")],
            },
        }
        print(f"[{rule}] 改动 {n_changed} 行 / {len(groups_hit)} 组 · "
              f"档位翻转 {len(flipped)} 组 · "
              f"全体一致率 {base_m['全体']['一致率']}→{m2['全体']['一致率']} · "
              f"假升 {base_m['全体']['假升']}→{m2['全体']['假升']} · "
              f"假杀 {base_m['全体']['假杀']}→{m2['全体']['假杀']}")

    # ---- ④ E-3 错域挂靠规模（只读统计，不改任何东西）✓✓
    scale = {"总行数": 0, "挂上词表": 0, "name挂靠": 0, "泛词name挂靠": 0,
             "错域挂靠": 0, "泛词且错域": 0, "判满足且泛词name": 0,
             "判满足且错域": 0, "门槛行且泛词name": 0, "门槛行且错域": 0,
             "按族": Counter(), "按标签": Counter(), "错域明细": []}
    for name, rows in groups.items():
        for r in rows:
            scale["总行数"] += 1
            if not r.get("挂上词表"):
                continue
            scale["挂上词表"] += 1
            nm = (r.get("挂靠方式") or "") == "name"
            gen = is_generic_anchor(r)
            wd = is_wrong_domain(r)
            if nm:
                scale["name挂靠"] += 1
            if gen:
                scale["泛词name挂靠"] += 1
            if wd:
                scale["错域挂靠"] += 1
                scale["按族"][f"{r.get('tag_family')}→{wd}"] += 1
                scale["按标签"][f"{r.get('tag_name')}（{r.get('tag_family')}）"] += 1
                if len(scale["错域明细"]) < 200:
                    scale["错域明细"].append({
                        "组": r.get("组"), "req_code": r.get("req_code"),
                        "text": r.get("text"), "level": r.get("level"),
                        "state": r.get("state"), "score": r.get("score"),
                        "is_gate": bool(r.get("is_gate")),
                        "tag_name": r.get("tag_name"), "tag_family": r.get("tag_family"),
                        "挂靠方式": r.get("挂靠方式"), "挂靠依据": r.get("挂靠依据"),
                        "错域": wd})
            if gen and wd:
                scale["泛词且错域"] += 1
            if r.get("state") == "满足" and gen:
                scale["判满足且泛词name"] += 1
            if r.get("state") == "满足" and wd:
                scale["判满足且错域"] += 1
            if r.get("is_gate") and gen:
                scale["门槛行且泛词name"] += 1
            if r.get("is_gate") and wd:
                scale["门槛行且错域"] += 1
    scale["按族"] = dict(scale["按族"].most_common(20))
    scale["按标签"] = dict(scale["按标签"].most_common(20))

    # ---- ④b R1 的逐行改动明细（人工核对用）✓✓
    g1 = {k: [dict(r) for r in v] for k, v in groups.items()}
    flat1 = []
    for rows in g1.values():
        for r in rows:
            r["原状态"] = r.get("state")
            flat1.append(r)
    _, ch1 = apply_rule(flat1, "R1")
    for c in ch1:
        c["新状态"] = c["新状态"]
    r1_detail = {
        "改动行": ch1,
        "按挂靠依据": dict(Counter(c["挂靠依据"] for c in ch1).most_common(30)),
        "按标签": dict(Counter(c["tag_name"] for c in ch1).most_common(20)),
    }

    out = {
        "口径": {
            "标签": args.labels,
            "冻结件": args.freeze_file,
            "定稿格": FINAL_SPEC,
            "档位线": THR,
            "覆盖度护栏": COVERAGE_FLOOR,
            "泛词白名单条数": len(GENERIC_ANCHORS),
            "域规则条数": len(DOMAIN_RULES),
            "注意": "行级近似模拟：产物无「命中信号数」明细 ⇒ 只能按行降级 ⇒ "
                    "结论只作方向性判断，不作上线依据",
        },
        "基线指标": base_m,
        "规则模拟": results,
        "R1_改动明细": r1_detail,
        "E3_错域挂靠规模": scale,
    }
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with io.open(args.out, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)
    print(f"落盘：{args.out}")
    print(f"[E-3 规模] 挂上词表 {scale['挂上词表']} 行 · 泛词name {scale['泛词name挂靠']} · "
          f"错域 {scale['错域挂靠']} · 泛词且错域 {scale['泛词且错域']} · "
          f"判满足且错域 {scale['判满足且错域']} · 门槛行且错域 {scale['门槛行且错域']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
