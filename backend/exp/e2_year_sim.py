# -*- coding: utf-8 -*-
"""**E-2 模拟读数**（只读）⇒ 「按简历自述总年限判年限要求」会变成什么样 ✓✓

## 它回答什么 ✓✓

E-2（已定死）：**判定层按文本识别年限类 must 要求 + 核简历自述总年限**
（不靠 `is_gate`、不靠日历年覆盖、不靠门槛层字面信号）⇒ ⇒
⇒ ⇒ 本脚本**不改任何行为**，只做**模拟**：把 121 行年限类要求按 E-2 口径判一遍 ⇒
⇒ ⇒ **看它与现状（`state` / `gate_state`）差在哪、差多少** ✓✓

## 口径 ✓✓

* 要求要的年限 N = `parse_min_years(text)`（**与判定层同一函数**）✓✓
* 简历自述总年限 M = 简历文本里「N 年经验 / N 年以上…经验」这类**自述**（**不是**工作经历起止日期）✓✓
* E-2 判读：`M ≥ N` ⇒ **通过**；`M < N` ⇒ **不通过**；**M 抽不到** ⇒ **不可判**（⚠️ 这一档要单独看）✓✓

## 用法 ✓✓

```bash
cd backend
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/e2_year_sim.py \
  --probe "DW40=<绝对路径>/aijm_caliber_reqs.json" \
  --manifest "DW40=exp/samples/manifest_dw40.json" \
  --probe "留出集81=<绝对路径>/aijm_caliber_reqs.json" \
  --manifest "留出集81=exp/samples/manifest_holdout81.json"
```
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import Counter
from typing import Any, Dict, List, Optional

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
if BACKEND not in sys.path:
    sys.path.insert(0, BACKEND)

from app.services.year_verify import parse_min_years  # noqa: E402

SAMPLES = os.path.join(BACKEND, "exp", "samples")

#: **简历自述总年限**：标题行里的「N 年经验」这类自述 ✓✓
#: ⚠️ 只认「自述」⇒ 不从工作经历起止日期推（那是日历年覆盖口径 ≠ E-2 口径）✓✓
SELF_YEARS = [
    re.compile(r"(\d{1,2})\s*年\s*(?:以上)?\s*(?:相关)?经验"),
    re.compile(r"(\d{1,2})\s*年\s*(?:以上)?\s*(?:工作|从业|行业)"),
    re.compile(r"(?:经验|从业)\s*[:：]?\s*(\d{1,2})\s*年"),
]


def self_reported_years(text: str) -> Optional[int]:
    """简历**自述**的总年限；抽不到返回 None ✓✓"""
    for pat in SELF_YEARS:
        m = pat.search(text)
        if m:
            n = int(m.group(1))
            if 0 <= n <= 50:
                return n
    return None


def load_resume_map(manifest_path: str) -> Dict[str, Dict[str, Any]]:
    with open(manifest_path, "r", encoding="utf-8") as fh:
        man = json.load(fh)
    out: Dict[str, Dict[str, Any]] = {}
    for item in man.get("inputs") or []:
        name = str(item.get("name") or "")
        rp = str(item.get("resume") or "")
        path = rp if os.path.isabs(rp) else os.path.join(SAMPLES, rp)
        years = None
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as fh:
                years = self_reported_years(fh.read())
        out[name] = {"简历": os.path.basename(rp), "自述年限": years}
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="E-2 模拟读数（只读）")
    ap.add_argument("--probe", action="append", required=True)
    ap.add_argument("--manifest", action="append", required=True)
    ap.add_argument("--out", default="exp/holdout/e2_year_sim.json")
    args = ap.parse_args()

    manifests: Dict[str, Dict[str, Dict[str, Any]]] = {}
    for spec in args.manifest:
        if "=" not in spec:
            raise SystemExit(f"--manifest 格式应为「样本集名=路径」：{spec}")
        name, path = spec.split("=", 1)
        manifests[name] = load_resume_map(path)

    detail: List[Dict[str, Any]] = []
    grand = Counter()
    resume_missing = Counter()
    for spec in args.probe:
        if "=" not in spec:
            raise SystemExit(f"--probe 格式应为「样本集名=路径」：{spec}")
        name, path = spec.split("=", 1)
        rmap = manifests.get(name) or {}
        with open(path, "r", encoding="utf-8") as fh:
            rows = json.load(fh)
        cnt = Counter()
        for r in rows:
            text = str(r.get("text") or "")
            n = parse_min_years(text)
            if n is None:
                continue
            grp = str(r.get("组") or "")
            info = rmap.get(grp) or {}
            m = info.get("自述年限")
            if m is None:
                resume_missing[name] += 1
            if m is None:
                verdict = "不可判"
            elif int(m) >= int(n):
                verdict = "通过"
            else:
                verdict = "不通过"
            cnt["年限类行"] += 1
            cnt[f"E-2 判读={verdict}"] += 1
            cur_state = str(r.get("state") or "")
            cnt[f"现状 state={cur_state}"] += 1
            gs = str(r.get("gate_state") or "")
            cnt[f"现状 gate_state={gs or '(空)'}"] += 1
            #: 与现状的差异（只比「是否被当作通过」）✓✓
            cur_pass = (cur_state == "满足")
            new_pass = (verdict == "通过")
            if cur_pass and not new_pass:
                cnt["差异：现状满足 → E-2 不通过/不可判"] += 1
            elif not cur_pass and new_pass:
                cnt["差异：现状未满足 → E-2 通过"] += 1
            else:
                cnt["差异：无"] += 1
            detail.append({
                "样本集": name, "组": grp, "req_code": r.get("req_code"),
                "要求": text, "要的年限 N": n,
                "简历": info.get("简历"), "自述年限 M": m,
                "E-2 判读": verdict,
                "现状 state": cur_state, "现状 gate_state": gs or None,
                "现状 is_gate": r.get("is_gate"),
                "挂靠方式": r.get("挂靠方式"),
            })
        grand.update(cnt)
        print(f"[模拟] {name}: 年限类 {cnt['年限类行']} ⇒ "
              f"通过 {cnt['E-2 判读=通过']} / 不通过 {cnt['E-2 判读=不通过']} / 不可判 {cnt['E-2 判读=不可判']}")
        print(f"        差异：现状未满足→E-2通过 {cnt['差异：现状未满足 → E-2 通过']} 行；"
              f"现状满足→E-2不过 {cnt['差异：现状满足 → E-2 不通过/不可判']} 行")

    doc = {
        "口径": {
            "N": "parse_min_years(要求文本) —— 与判定层同一函数",
            "M": "简历**自述**总年限（正则取「N 年经验」这类自述）⇒ 不从工作经历起止推",
            "E-2 判读": "M ≥ N ⇒ 通过；M < N ⇒ 不通过；M 抽不到 ⇒ 不可判",
            "纪律": "**只统计、不改任何行为** ⇒ 生产逐位不变",
        },
        "简历自述缺失": dict(resume_missing),
        "总账": dict(grand),
        "明细": detail,
    }
    out = args.out if os.path.isabs(args.out) else os.path.join(BACKEND, args.out)
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=1)
    print(f"落盘：{out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
