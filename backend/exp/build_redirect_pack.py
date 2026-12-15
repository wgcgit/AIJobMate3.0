# -*- coding: utf-8 -*-
"""**挂靠改挂盲标派发包**生成器（只读）✓✓⚠️

## 它做什么 ✓✓

给「这条要求**应该**挂到哪个标签」这件事**做盲标** ⇒ ⇒ 产出下一刀要用的**改挂表** ✓✓

（下一刀的落点为什么是「改挂表」而不是「黑名单」⇒ 见实跑报告 §17 ✓✓）

## ⚠️ 盲标红线（硬约束）✓✓⚠️

派发包里**不许出现**：产品分数 / 档位 / 判定结果 / 权重 / 当前挂靠的标签 ⇒ ⇒
**为什么**：
* 给分数 ⇒ 标注员会被分数带跑 ⇒ **测的就不是挂靠准不准了** ⚠️
* 给当前挂靠 ⇒ 那是**错的那一个** ⇒ 泄题 + 锚定偏置 ⇒ **测出来是「锚定偏差」不是「判读」** ⚠️
⇒ ⇒ 本脚本**主动不读**这些字段（只取要求文本）⇒ ⇒ **红线上有一道机器守卫** ✓✓

## 候选标签清单怎么来（不泄题）✓✓

**信号相交法**：候选 = 词表里 `required_signals` 与**要求文本**有交集的标签（**不限族**）✓✓
⇒ ⇒ 这是独立于「当前挂靠」的第三种口径 ⇒ ⇒ **天然无泄漏** ✓✓
⇒ ⇒ 候选通常很少（一条要求真正在讲的信号就那几个）⇒ ⇒ **标注员读得完** ✓✓

## 产出 ✓✓

* `exp/label_tasks/redirect_<批次>_<序号>.json`（**默认写到仓库外**，见 `--out-dir`）✓✓
* 每件：**组名 + 要求文本 + 候选标签清单 + 留空栏**（选中的标签 / 理由）⇒ ⇒ **无分数、无档位、无判定** ✓✓

## 用法 ✓✓

```bash
cd backend
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/build_redirect_pack.py \
  --probe "DW40=<绝对路径>/aijm_caliber_reqs.json" \
  --probe "留出集81=<绝对路径>/aijm_caliber_reqs.json" \
  --batch 1 --out-dir "<绝对路径>/aijm_redirect_b1"
```
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
if BACKEND not in sys.path:
    sys.path.insert(0, BACKEND)

#: 命中状态的行（= 实跑报告 §8.1 口径）✓✓
HIT_STATES = ("满足", "部分满足")

#: 批次定义（来自 §15 的人工初版判定）✓✓
#: 第 1 批 = 人工判「错域」的词；第 2 批 = 人工判「需按域判」的词 ✓✓
BATCH_WORDS: Dict[int, List[str]] = {
    1: ["数据", "运营", "接口", "需求"],
    2: ["增长", "性能", "用户", "并发"],
}

#: 每件包多少组 ✓✓
PER_PACK = 9

#: ⚠️ **派发包里绝对不许出现的键**（盲标红线）✓✓⚠️
FORBIDDEN_KEYS = {
    "score", "scores", "band", "level", "state", "gate_state", "weight",
    "is_gate", "分数", "档位", "判定", "挂靠", "tag_name", "tag_id",
    "挂靠依据", "挂靠方式", "挂靠说明",
}


def load_rows(path: str) -> List[Dict[str, Any]]:
    with open(path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, list):
        raise SystemExit(f"探针产物不是行列表：{path}")
    return data


def load_tag_catalog() -> List[Dict[str, Any]]:
    """从本地库读词表（族 / 标签名 / 细项信号）⇒ 只读 ✓✓"""
    from app.db.database import SessionLocal  # noqa: E402
    from app.models.tag import StandardAbilityTag  # noqa: E402

    out: List[Dict[str, Any]] = []
    sess = SessionLocal()
    try:
        for row in sess.query(StandardAbilityTag).all():
            try:
                sigs = json.loads(row.required_signals or "[]")
            except (TypeError, ValueError):
                sigs = []
            out.append({
                "标签": row.standard_name,
                "族": row.family_id,
                "细项信号": [str(s) for s in sigs],
            })
    finally:
        sess.close()
    return out


def candidates_for(text: str, catalog: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """**信号相交法**：候选 = 细项信号与要求文本有交集的标签（不限族）✓✓"""
    hits: List[Dict[str, Any]] = []
    for tag in catalog:
        matched = [s for s in tag["细项信号"] if s and s in text]
        if matched:
            hits.append({"标签": tag["标签"], "族": tag["族"], "命中信号": matched})
    hits.sort(key=lambda h: (-len(h["命中信号"]), h["标签"]))
    return hits


def assert_blind(pack: Dict[str, Any]) -> None:
    """**盲标红线守卫**：包里不许有分数/档位/判定/当前挂靠 ✓✓⚠️"""
    blob = json.dumps(pack, ensure_ascii=False)
    for key in FORBIDDEN_KEYS:
        if f'"{key}"' in blob:
            raise SystemExit(f"❌ 派发包里出现了红线字段：{key!r} ⇒ 停下")


def main() -> int:
    ap = argparse.ArgumentParser(description="挂靠改挂盲标派发包生成器（只读）")
    ap.add_argument("--probe", action="append", required=True)
    ap.add_argument("--batch", type=int, required=True, choices=sorted(BATCH_WORDS))
    ap.add_argument("--out-dir", required=True)
    args = ap.parse_args()

    words = set(BATCH_WORDS[args.batch])
    catalog = load_tag_catalog()
    print(f"[词表] 读到 {len(catalog)} 个标签")

    #: 一条要求在同一批里出现多次 ⇒ 按文本去重（同一文本同一判读）✓✓
    items: Dict[str, Dict[str, Any]] = {}
    stats = Counter()
    for spec in args.probe:
        if "=" not in spec:
            raise SystemExit(f"--probe 格式应为「样本集名=路径」：{spec}")
        name, path = spec.split("=", 1)
        for r in load_rows(path):
            if str(r.get("挂靠方式") or "") != "name":
                continue
            if str(r.get("state") or "") not in HIT_STATES:
                continue
            word = str(r.get("挂靠依据") or "")
            if word not in words:
                continue
            text = str(r.get("text") or "").strip()
            if not text:
                continue
            stats["取到行"] += 1
            if text in items:
                items[text]["出现次数"] += 1
                continue
            cands = candidates_for(text, catalog)
            stats["候选为空的行"] += 1 if not cands else 0
            items[text] = {
                "组": f"R{args.batch}_{len(items) + 1:03d}",
                "要求原文": text,
                "候选标签": cands,
                "出现次数": 1,
                "标注": {"应挂标签": "", "理由": ""},
            }
    print(f"[取样] 第 {args.batch} 批（词：{'、'.join(sorted(words))}）⇒ "
          f"取到 {stats['取到行']} 行 ⇒ 去重后 {len(items)} 条要求")
    if not items:
        print("⚠️ 这一批没有取到行 ⇒ 检查词表/产物")
        return 1

    ordered = list(items.values())
    os.makedirs(args.out_dir, exist_ok=True)
    packs: List[str] = []
    for i in range(0, len(ordered), PER_PACK):
        chunk = ordered[i:i + PER_PACK]
        pack = {
            "任务": f"挂靠改挂盲标 · 第 {args.batch} 批 · 第 {i // PER_PACK + 1} 件",
            "说明": "每组给一条**岗位要求原文**与**候选标签清单**（按信号相交生成）"
                    "⇒ 请判断这条要求**应该**挂到哪个标签。"
                    "⚠️ **候选为空、或候选都不合适时 ⇒ 直接写你认为对应的能力名**（不用在候选里挑）"
                    "⇒ 再写一句理由（这条要求在讲什么能力）。"
                    "⚠️ 只判「这条要求在讲什么能力」，**不判简历、不打分、不排优劣**。",
            "组数": len(chunk),
            "组": chunk,
        }
        assert_blind(pack)
        name = f"redirect_b{args.batch}_{i // PER_PACK + 1:02d}.json"
        path = os.path.join(args.out_dir, name)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(pack, fh, ensure_ascii=False, indent=1)
        packs.append(name)
        print(f"  落盘 {name}（{len(chunk)} 组）")

    #: 汇总（同样过红线守卫）✓✓
    empty = [it["要求原文"] for it in ordered if not it["候选标签"]]
    manifest = {
        "批次": args.batch,
        "词": sorted(words),
        "取到行": stats["取到行"],
        "去重后要求数": len(items),
        "候选为空的要求数": len(empty),
        "候选为空的要求": empty,
        "包": packs,
        "盲标红线": "包内**无分数 / 无档位 / 无判定 / 无当前挂靠** ⇒ 已过机器守卫",
    }
    assert_blind(manifest)
    mpath = os.path.join(args.out_dir, f"redirect_b{args.batch}_manifest.json")
    with open(mpath, "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, ensure_ascii=False, indent=1)
    print(f"  落盘 manifest（{len(packs)} 件）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
