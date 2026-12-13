"""波 3 口径 B —— 软素质标签清单的再生成工具（2026-12-13 主理人拍板）

## 这份清单是什么 ✓ ✓

`app/data/soft_skill_tags.json` = 「软素质类」识别规则的**落地载体**（决策包
`exp/packs/波3_软素质口径候选_20261213.md` §4 规则 (a) / §10 的 62 标签清单）。

**派生方法（与决策包 §10 逐字同口径）**：

1. 词表 DB 全量条目的**标准名**做包含匹配，词面 = `SOFT_NAME_LEXICON`
   （协作/协同/沟通/协调/意识/态度/责任心/抗压/团队/素养/亲和/情绪/软技能/
   学习力/执行力/适应，16 词）；
2. 剔除**撞词工艺标签** `SOFT_TAG_EXCLUDE`（设计协作工具 = Figma/蓝湖工具、
   产品市场协同PMF = 产品市场契合工艺、团队技术分享 = 技术布道工艺）；
3. 同名标签跨族重复（抗压能力×9、沟通表达能力×7…共 7 组 32 条）**全部计入**，
   落盘时按唯一名去重（运行时按名匹配，等价于按条匹配）。

**为什么落盘而不是运行时扫库**：判定层（`anchors.compute_anchors`）
**不许自己查库**（分组从对齐阶段带下来，判定层不认词表）——
所以识别只能吃随要求带下来的标签名 × 这份静态清单。
词表变了 ⇒ 重跑本脚本再生成（名字对不上的要求不会被误判，
只会让新软素质标签暂时进不了窗口——`--check` 会把漂移喊出来）。

## 用法 ✓ ✓

```bash
cd backend
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/generate_soft_skill_tags.py           # 重新生成
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/generate_soft_skill_tags.py --check   # 只校验漂移
```

`--check` 退出码 0 = 清单与 DB 现状一致；1 = 有漂移（重跑生成并走测试）。
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import sys
from typing import List, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

#: 标签名称的软素质词面 —— **与决策包 §4/§10、波 3 备料脚本逐字同源** ✓ ✓
SOFT_NAME_LEXICON: Tuple[str, ...] = (
    "协作", "协同", "沟通", "协调", "意识", "态度", "责任心", "抗压",
    "团队", "素养", "亲和", "情绪", "软技能", "学习力", "执行力", "适应",
)

#: 撞词的工艺/工具类假阳性 —— 人工剔除，决策包 §10 写明 ✓ ✓
SOFT_TAG_EXCLUDE: frozenset = frozenset(
    {"设计协作工具", "产品市场协同PMF", "团队技术分享"}
)

#: 落盘目标 —— 判定层的唯一清单来源（`anchors.py` 加载它）
TARGET = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    os.pardir, "app", "data", "soft_skill_tags.json",
)


def derive_from_index(index) -> Tuple[List[str], int]:
    """从词表索引派生 (唯一名列表, 条目数)。

    条目数含跨族同名重复（今天 = 62）；唯一名 = 运行时匹配键（今天 = 37）。
    """
    names: List[str] = []
    count = 0
    for entry in index.entries:
        name = str(getattr(entry, "name", "") or "").strip()
        if not name or name in SOFT_TAG_EXCLUDE:
            continue
        if any(k in name for k in SOFT_NAME_LEXICON):
            count += 1
            if name not in names:
                names.append(name)
    return sorted(names), count


def build_doc(names: List[str], entry_count: int) -> dict:
    return {
        "generated_at": datetime.date.today().isoformat(),
        "rule": "词表标准名含软素质词（lexicon 包含匹配），剔除撞词工艺标签"
                "（exclude）；同名跨族重复计入 entry_count，运行时按 names 匹配",
        "source": "词表 DB（standard_tags 全量）实扫；派生方法与再生成命令见"
                  " exp/generate_soft_skill_tags.py（波 3 口径 B，"
                  "2026-12-13 主理人拍板）",
        "lexicon": list(SOFT_NAME_LEXICON),
        "exclude": sorted(SOFT_TAG_EXCLUDE),
        "entry_count": entry_count,
        "names": names,
    }


def comparable(doc: dict) -> dict:
    """参与漂移比较的字段（generated_at 不比）✓ ✓"""
    return {k: doc.get(k) for k in ("lexicon", "exclude", "entry_count", "names")}


def main() -> int:
    ap = argparse.ArgumentParser(description="软素质标签清单再生成 / 漂移校验")
    ap.add_argument("--check", action="store_true",
                    help="只校验现有清单与词表 DB 是否一致，不写盘")
    args = ap.parse_args()

    from app.db.database import SessionLocal
    from app.services.vocabulary_loader import load_index

    db = SessionLocal()
    try:
        index = load_index(db, with_vectors=False)
    finally:
        db.close()

    names, entry_count = derive_from_index(index)
    print(f"词表条目 {len(index)}；软素质标签 {entry_count} 条"
          f"（唯一名 {len(names)} 个）", flush=True)
    if entry_count == 0:
        print("⇒ 派生结果为空 —— 词表没 seed 或库不对，**不写盘**（防清空清单）",
              flush=True)
        return 2

    doc = build_doc(names, entry_count)

    existing = None
    if os.path.exists(TARGET):
        with open(TARGET, encoding="utf-8") as f:
            existing = json.load(f)

    if args.check:
        if existing is None:
            print(f"⇒ 清单文件缺失：{TARGET}", flush=True)
            return 1
        if comparable(existing) == comparable(doc):
            print("⇒ 清单与词表 DB 一致 ✓", flush=True)
            return 0
        old_names = set(existing.get("names") or [])
        new_names = set(names)
        print("⇒ 清单与词表 DB 有漂移 ⚠️", flush=True)
        print(f"   词表新增（清单缺）：{sorted(new_names - old_names)}", flush=True)
        print(f"   词表已删（清单多）：{sorted(old_names - new_names)}", flush=True)
        print(f"   entry_count：清单 {existing.get('entry_count')} → DB {entry_count}",
              flush=True)
        return 1

    with open(TARGET, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print(f"⇒ 已写入 {TARGET}", flush=True)
    if existing is not None and comparable(existing) != comparable(doc):
        print("⚠️ 本次写入相对旧清单有漂移 —— 记得同步跑软素质窗口的测试",
              flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
