"""B 类 8 条复检：信号重写后「证据在却判未证明」应翻正（波 1 验收判据 1）

## 与骨架的差别

骨架建议「读判定包 → 探针类逐条重判」。**不需要重跑判定** ——
b4 探针产物（`%TEMP%/aijm_caliber/aijm_caliber_reqs.json`，50 组 / 1215 条要求，
批 3 灌库之后跑的）已经带着**当前词表**下每条要求的
改后状态 / 分数 / 挂靠标签 / 挂靠方式 / 挂靠依据。

⇒ 本脚本只做**对照与归因**：
判定包（2026-12-03，改前）× 误判体检（8 条 B 的要求与证据）
× b4 产物（改后）× 覆盖层 24 签名单（`app/data/tag_signal_overrides.json`）。
**离线、零模型调用、只读、不写任何文件。**

## 判据

- 单条翻正：改后 `state != 简历未证明`。
- 验收：**≥6/8 翻正 ⇒ 通过**（目标 8/8）。
  ⚠️ **判据已修订（2026-12-13，主理人拍板，commit 85cf590）**：实测 **1/8**，
  归因证实 0 条信号层可修 ⇒ 「≥6/8」作废、**认 1/8、移交波 2、不补批**
  （spec §2.3 判据 1 修订版）。脚本里的 `_GATE = 6` 与「未过 ❌」打印只保留
  当时的机械口径，**不再作为波 1 验收结论**——重跑本脚本看到 FAIL 属预期。
- 未翻正的逐条归因（三桶）：
  1. **信号层可修** —— 毒标签在本波 24 个覆盖标签内，但信号还不够贴；
  2. **名称/同义词层** —— 毒源在覆盖层碰不到的路径（名称核心词 / 同义词，
     就算标签本身在 24 内也一样碰不到）⇒ 移交波 2；
  3. **种子泛词 · 毒标签在 24 外** —— 泛用信号挂在未被覆盖层重写的标签上
     ⇒ 覆盖层扩容才能治 ⇒ 同样移交波 2。
- 另设「证据本身弱（原清单误报）」桶：机械检查是
  「证据是否命中锚定标签的任一信号」；语义裁决以 U2 走查（认 45/不认 3）为准。

## 数据新鲜度护栏

b4 产物必须同时满足：1215 条 + 抽查 UI-UX_01 R09 ≠ 简历未证明
（批 3 翻转审计里的已知翻正，b3 里它是 部分/1）。不满足 ⇒ 打印 NEEDS_CONTEXT 并退出 2。

## 用法

```bash
cd backend
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/recheck_b_class.py
```
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services.vocabulary import contains_signal, normalize_for_match  # noqa: E402

#: **8 条 B 类（组, req_code）** —— 与 Task 8 brief 的硬编码清单一致；
#: 运行时与 `误判体检_20261204.json` 的 类=='B' 逐对核对，不一致时以 JSON 为准并声明。
B_ITEMS = [
    ("后端开发_02_same_10_java_backend2", "R02"),
    ("电商后端_01_same_06_java_ecom", "R24"),
    ("数据分析_02_same_07_data2", "R09"),
    ("软件测试_01_same_09_qa", "R07"),
    ("UI-UX设计_01_same_12_uiux", "R01"),
    ("UI-UX设计_01_same_12_uiux", "R16"),
    ("人力资源_01_same_16_hr", "R07"),
    ("后端开发_01_same_02_java_strong", "R05"),
]

#: 新鲜度抽查：批 3 的已知翻正（b3 部分/1 → b4 满足/4）。
_SPOT_CHECK = ("UI-UX设计_01_same_12_uiux", "R09")
_EXPECTED_RECORDS = 1215

#: 验收门。
_GATE = 6

_EXP_DIR = Path(__file__).resolve().parent
_PACKS = _EXP_DIR / "packs"
_OVERRIDES = _EXP_DIR.parent / "app" / "data" / "tag_signal_overrides.json"
_DUMP = Path(tempfile.gettempdir()) / "aijm_caliber" / "aijm_caliber_reqs.json"


def _load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _evidence_hits(evidence: str, signals: list) -> list:
    """证据文本命中了锚定标签的哪些 required_signals（机械检查）。"""
    hay = normalize_for_match(evidence)
    return [s for s in signals if s and (
        contains_signal(hay, s) or contains_signal(s, hay)
    )]


def _attribute(way: str, covered: bool) -> str:
    """未翻正条目的三桶归因（挂靠路径 × 是否覆盖签）。

    「锚定签信号是否看得见证据」由调用方统一追加，不在这里重复。
    """
    if way in ("name", "synonym"):
        scope = "标签在 24 签内" if covered else "标签在 24 签外"
        return f"名称/同义词层 ⇒ 移交波 2（{scope}，毒源在「{way}」路径）"
    if way == "signal" and not covered:
        return "种子泛用信号 · 毒标签在 24 外 ⇒ 移交波 2（扩覆盖层）"
    if way == "signal" and covered:
        return "信号层可修（毒标签在 24 内但信号还不够贴）"
    return f"挂靠方式「{way}」不在预期路径集，人工归因"


def main() -> int:
    findings = _load_json(_PACKS / "误判体检_20261204.json")
    pack = _load_json(_PACKS / "判定包_20261203.json")
    dump = _load_json(_DUMP)
    overrides = _load_json(_OVERRIDES)

    # ---- 新鲜度护栏 ----
    spot = next((r for r in dump
                 if r["组"] == _SPOT_CHECK[0] and r["req_code"] == _SPOT_CHECK[1]), None)
    problems = []
    if len(dump) != _EXPECTED_RECORDS:
        problems.append(f"b4 产物条数 {len(dump)} ≠ {_EXPECTED_RECORDS}")
    if spot is None:
        problems.append(f"抽查条 {_SPOT_CHECK} 不在 b4 产物里")
    elif spot["state"] == "简历未证明":
        problems.append(
            f"抽查条 {_SPOT_CHECK[1]} 状态 = 简历未证明 ⇒ 产物疑似批 3 之前")
    if problems:
        print("NEEDS_CONTEXT —— b4 产物新鲜度检查未过：")
        for p in problems:
            print(f"  - {p}")
        return 2
    print(f"新鲜度 ✓：{len(dump)} 条（批 3 之后），抽查 {_SPOT_CHECK[1]} = "
          f"{spot['state']}/{spot.get('score')} ✓")

    # ---- 误判体检的 B 类 ↔ brief 清单 逐对核对 ----
    json_b = {(f["组"], f["req_code"]): f
              for f in findings["findings"] if f["类"] == "B"}
    brief_set = set(B_ITEMS)
    json_set = set(json_b)
    if brief_set != json_set:
        print(f"⚠️ brief 清单与误判体检 JSON 不一致：仅 brief 有 {sorted(brief_set - json_set)}"
              f"，仅 JSON 有 {sorted(json_set - brief_set)} ⇒ **以 JSON 为准**")
        items = sorted(json_set)
    else:
        items = list(B_ITEMS)

    # ---- 索引：改前（判定包）----
    pre = {}
    for g in pack:
        for r in g["rows"]:
            pre[(g["name"], r["req_code"])] = r
    cur = {(r["组"], r["req_code"]): r for r in dump}

    flipped = 0
    buckets: dict = {}
    rows = []
    for key in items:
        f = json_b[key]
        p = pre.get(key)
        c = cur.get(key)
        if p is None or c is None:
            rows.append((key, f, "缺数据", "", "——", "——"))
            buckets["缺数据"] = buckets.get("缺数据", 0) + 1
            continue
        # 改前双源核对：判定包 vs 误判体检（同一份 12-03 数据的两张表）
        if p["state"] != f["状态"] or p.get("score") != f["分数"]:
            print(f"⚠️ {key[1]}@{key[0]} 改前双源不一致：判定包 "
                  f"{p['state']}/{p.get('score')} vs 体检 {f['状态']}/{f['分数']}")
        pre_state = f"{p['state']}/{p.get('score')}"
        post_state = f"{c['state']}/{c.get('score')}"
        covered = c["tag_name"] in overrides
        evidence = " ".join(f["证据"])
        hits = _evidence_hits(evidence, c.get("tag_signals") or [])
        if c["state"] != "简历未证明":
            verdict = f"翻正 ✅（靠{c['挂靠方式']}路径挂 {c['tag_name']}#{c['tag_id']}，"
            verdict += f"证据命中该签信号 {hits}）"
            buckets["翻正"] = buckets.get("翻正", 0) + 1
            flipped += 1
        else:
            verdict = "未翻正 ✗ " + _attribute(c["挂靠方式"], covered)
            if not hits:
                verdict += "；锚定签信号 0 见证据"
            bucket = verdict.split("⇒")[0].split("；")[0].strip()
            buckets[bucket] = buckets.get(bucket, 0) + 1
        rows.append((key, f, pre_state, post_state,
                     f"{c['tag_name']}#{c['tag_id']}（{c['挂靠方式']}·{c['挂靠依据']}）",
                     verdict))

    # ---- 打印 ----
    print()
    print(f"{'组':<34} {'req':<4} {'改前':<10} {'改后':<10} 锚定标签（路径·依据）")
    print("-" * 110)
    for (g, rc), f, pre_s, post_s, anchor, verdict in rows:
        print(f"{g:<34} {rc:<4} {pre_s:<10} {post_s:<10} {anchor}")
        print(f"    要求：{f['要求']}　证据：{'；'.join(f['证据'])}")
        print(f"    ⇒ {verdict}")
    print("-" * 110)
    print()
    print(f"翻正 {flipped}/{len(items)}　（验收门 ≥{_GATE}/8）"
          f"　⇒ {'通过 ✅' if flipped >= _GATE else '未过 ❌'}")
    print("归因桶：")
    for k, v in buckets.items():
        print(f"  {k}: {v}")
    print()
    print("⚠️ 判据口径：翻正 = 改后 state ≠ 简历未证明（brief 判据原样）。"
          "未翻正条目的证据本身经 U2 走查全数「认」"
          "（走查结论_20261212.md），本轮无一改判「原清单误报」。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
