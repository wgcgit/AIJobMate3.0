# -*- coding: utf-8 -*-
"""**留出集扩样派发包**生成器（只读）⇒ 把留出集从 81 组扩到 ≥120 组 ✓✓

## 它解决什么 ✓✓

签字页第 4 项「扩真人标注 81 → ≥120 组」⇒ ⇒ **扩样必须满足三件事**，否则不合法 ⚠️⚠️：

1. **抽样不许看分数**（不然就是挑有利样本）⇒ ⇒ **从「可零模型重放的完整对宇宙」里抽**
   （`manifest_universe200.json` = 10 JD × 20 简历 = 200 对，**JD 缓存与简历缓存全命中**）✓✓
2. **新组必须能跑尺子** ⇒ ⇒ **宇宙里的对都有缓存** ⇒ ⇒ **扩出来的组直接能进离线尺子** ✓✓✓
3. **不许与已有组重叠** ⇒ ⇒ 排除**锚定集 50 / 留出集 81 / DW40 40** 用过的 (jd, resume) 对 ✓✓

⇒ ⇒ **抽样规则是确定性的**（按 JD 分层 + 最大余数法 + 按名排序）⇒ ⇒ **可复现、与分数无关** ✓✓

## 产出 ✓✓

* `exp/samples/manifest_holdout126.json`（81 + 45 = **126 组**）✓✓
* `exp/label_tasks/holdout126_r1_01..05.json` / `r2_01..05.json`（**10 件**，每件 9 组）
  ⇒ 形状与既有 `holdout81_r*_*.json` **一致** ⇒ ⇒ 任务书沿用 `exp/label_brief_model.md` ✓✓

## ⚠️ 盲标红线 ✓✓

派发包里**只有**组名 / JD 文件名 / 简历文件名 ⇒ ⇒ **无分数 / 无档位 / 无判定 / 无当前挂靠** ✓✓

## 用法 ✓✓

```bash
cd backend
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/build_expand_pack.py --target 45
```
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from collections import Counter
from typing import Any, Dict, List, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
for _p in (HERE, BACKEND):
    if _p not in sys.path:
        sys.path.insert(0, _p)

SAMPLES = os.path.join(BACKEND, "exp", "samples")
TASKS = os.path.join(BACKEND, "exp", "label_tasks")

#: 宇宙（可零模型重放的完整对宇宙）✓✓
UNIVERSE = "manifest_universe200.json"
#: 已有组（扩样必须避开）✓✓
EXISTING = ("manifest_holdout81.json", "manifest_anchor50.json", "manifest_dw40.json")

#: 每件包多少组 ✓✓
PER_PACK = 9

#: ⚠️ **派发包里绝对不许出现的键**（盲标红线）✓✓⚠️
FORBIDDEN_KEYS = {
    "score", "scores", "band", "level", "state", "gate_state", "weight",
    "is_gate", "分数", "档位", "判定", "挂靠", "tag_name", "tag_id",
    "挂靠依据", "挂靠方式", "挂靠说明", "S", "C",
}


def load_inputs(name: str) -> List[Dict[str, Any]]:
    with open(os.path.join(SAMPLES, name), "r", encoding="utf-8") as fh:
        man = json.load(fh)
    return list(man.get("inputs") or [])


def _order_key(jd: str, resume: str) -> str:
    """**组内排序键 = `sha256(jd+resume)`** ⇒ ⇒ **与文件名顺序解耦** ✓✓⚠️

    🔴 **为什么不能用「按文件名排序」**（2026-12-17 04:4x 实测出来的坑）⚠️⚠️：
    文件名序号与简历强弱**相关**（`resume_01..08` 多为基础/弱简历）⇒ ⇒
    「按文件名取前 N」⇒ ⇒ **等价于专挑弱简历** ⇒ ⇒ 实测后果：
    **45/45 新组覆盖度 < 0.3974 ⇒ 全部落进层 C** ⇒ ⇒ **一致率被系统性拉低、层分布被污染** ⚠️⚠️⚠️
    ⇒ ⇒ ⇒ **⇒ ⇒ 「抽样不许看分数」只防了显式看分数，防不住排序规则带来的隐性偏差** ⇒ ⇒
    ⇒ ⇒ **⇒ ⇒ 纪律要升级：抽样规则必须与「文件名顺序」解耦 + 抽样结果要做「层分布体检」** ✓✓✓✓
    ⇒ ⇒ **hash 排序 = 确定性的（同一批永远同一批）+ 无偏的（与任何文件属性无关）** ✓✓
    """
    raw = f"{jd}\x00{resume}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def allocate(available: Dict[str, List[str]], target: int) -> Dict[str, int]:
    """**确定性分层抽样**：每个 JD 等额起步，剩余名额按可用量从多到少补 ✓✓"""
    jds = sorted(available)
    caps = {j: len(available[j]) for j in jds}
    if sum(caps.values()) < target:
        raise SystemExit(f"可用对数不够：{sum(caps.values())} < 目标 {target}")
    alloc = {j: 0 for j in jds}
    base = target // len(jds)
    for j in jds:
        alloc[j] = min(base, caps[j])
    left = target - sum(alloc.values())
    # ⇒ 剩余名额按「还缺得多 + 可用得多」补 ⇒ 确定性 ✓✓
    order = sorted(jds, key=lambda j: (-(caps[j] - alloc[j]), j))
    i = 0
    while left > 0:
        j = order[i % len(order)]
        if alloc[j] < caps[j]:
            alloc[j] += 1
            left -= 1
        i += 1
        if i > 10000:
            break
    return alloc


def assert_blind(pack: Dict[str, Any]) -> None:
    """**盲标红线守卫** ✓✓⚠️"""
    blob = json.dumps(pack, ensure_ascii=False)
    for key in FORBIDDEN_KEYS:
        if f'"{key}"' in blob:
            raise SystemExit(f"❌ 派发包里出现了红线字段：{key!r} ⇒ 停下")


def main() -> int:
    ap = argparse.ArgumentParser(description="留出集扩样派发包生成器（只读）")
    ap.add_argument("--target", type=int, default=45, help="要扩多少组（默认 45 ⇒ 合计 126）")
    args = ap.parse_args()

    hold = load_inputs("manifest_holdout81.json")
    universe = load_inputs(UNIVERSE)
    used = set()
    for fname in EXISTING:
        for it in load_inputs(fname):
            used.add((it["jd"], it["resume"]))

    available: Dict[str, List[str]] = {}
    for it in universe:
        if (it["jd"], it["resume"]) in used:
            continue
        available.setdefault(it["jd"], []).append(it["resume"])
    for j in available:
        #: ⚠️ **按 hash 排序（不是按文件名）** ⇒ ⇒ 与文件名顺序解耦 ⇒ ⇒ 无偏 ✓✓
        available[j] = sorted(available[j], key=lambda r: _order_key(j, r))

    total_available = sum(len(v) for v in available.values())
    print(f"[宇宙] {len(universe)} 对 ⇒ 已被别的集合用掉 ⇒ 可扩 {total_available} 对")
    alloc = allocate(available, args.target)
    print(f"[分层] 每 JD 取 {alloc}")

    #: 组名接着留出集往下排 ⇒ 留出_82… ✓✓
    next_no = max(int(n.split("_")[1]) for n in (it["name"] for it in hold)) + 1
    added: List[Dict[str, Any]] = []
    for jd in sorted(available):
        for resume in available[jd][:alloc[jd]]:
            added.append({"name": f"留出_{next_no:02d}", "jd": jd, "resume": resume})
            next_no += 1
    print(f"[新增] {len(added)} 组（留出_{len(hold) + 1:02d} … 留出_{next_no - 1:02d}）")

    #: 合并 manifest ✓✓
    manifest = {
        "说明": f"留出集 {len(hold) + len(added)} 组 = 原 {len(hold)} 组 + 扩样 {len(added)} 组"
                f"（扩样来自可零模型重放的完整对宇宙，分层确定性抽样，**抽样全程不看分数**）",
        "生成时间": "2026-12-17",
        "扩样规则": {
            "宇宙": UNIVERSE,
            "避开": list(EXISTING),
            "分层": "按 JD 等额起步 + 剩余名额按可用量补（最大余数法的确定性版本）",
            "组内排序": "**按 sha256(jd+resume) 排序** ⇒ 与文件名顺序解耦 ⇒ 无偏且可复现 ⚠️⚠️"
                         "（2026-12-17 实测：按文件名排序会专挑弱简历 ⇒ 45/45 落层 C ⇒ 抽了有偏样本）",
            "纪律": "**抽样不看分数 / 不看档位 / 不看判定** ⇒ 不挑有利样本",
        },
        "inputs": list(hold) + added,
    }
    mpath = os.path.join(SAMPLES, f"manifest_holdout{len(hold) + len(added)}.json")
    with open(mpath, "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, ensure_ascii=False, indent=1)
    print(f"  落盘 manifest（{len(hold) + len(added)} 组）")

    #: 派发包（R1 / R2 两轮）⇒ 只含**新增**的组 ✓✓
    os.makedirs(TASKS, exist_ok=True)
    n_new = len(added)
    total = len(hold) + n_new
    packs: List[str] = []
    for rnd in ("R1", "R2"):
        for i in range(0, n_new, PER_PACK):
            chunk = added[i:i + PER_PACK]
            pack = {
                "轮次": rnd,
                "分片": f"r{ rnd[1]}_{i // PER_PACK + 1:02d}",
                "基准目录": "exp/samples",
                "说明": "每行一组：只读 jd 与 resume 两个文件，按《标注任务书（模型盲标）》"
                        "给四档 + 把握 + 一句话理由 ⇒ 写入 --out 指定的 JSON。"
                        "⚠️ 组名是编号不是答案；不许看产品侧任何数据。",
                "组": chunk,
            }
            assert_blind(pack)
            name = f"holdout{total}_{rnd.lower()}_{i // PER_PACK + 1:02d}.json"
            with open(os.path.join(TASKS, name), "w", encoding="utf-8") as fh:
                json.dump(pack, fh, ensure_ascii=False, indent=1)
            packs.append(name)
    print(f"  落盘派发包 {len(packs)} 件（R1/R2 各 {len(packs) // 2} 件）")

    summary = {
        "扩样": {
            "宇宙对数": len(universe), "已用对数": len(used),
            "可扩对数": total_available, "实扩组数": n_new,
            "扩后合计": total,
            "按 JD 分层取样": {j: alloc[j] for j in sorted(alloc)},
            "抽样纪律": "全程不看分数/档位/判定 ⇒ 不挑有利样本",
        },
        "manifest": os.path.basename(mpath),
        "派发包": packs,
        "盲标红线": "包内只有组名 / JD 文件名 / 简历文件名 ⇒ 已过机器守卫",
    }
    assert_blind(summary)
    spath = os.path.join(TASKS, f"holdout{total}_expand_manifest.json")
    with open(spath, "w", encoding="utf-8") as fh:
        json.dump(summary, fh, ensure_ascii=False, indent=1)
    print(f"  落盘汇总（{os.path.basename(spath)}）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
