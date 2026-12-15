# -*- coding: utf-8 -*-
"""**E-2 靶子普查**（只读）⇒ 「年限类 must 要求」的规模与当前判定状况 ✓✓

## 它回答什么 ✓✓

E-2（已定死的口径）= **判定层按文本识别年限类 must 要求 + 核简历自述总年限**
（不靠 `is_gate`、不靠日历年覆盖、不靠门槛层字面信号）⇒ ⇒
⇒ ⇒ 本脚本只回答一件事：**靶子有多大、现在被判成什么样** ✓✓
⇒ ⇒ **不实现、不改任何行为** ⇒ 生产逐位不变 ✓✓

## 口径 ✓✓

* 「年限类要求」= `parse_min_years(text)` 抽得到 N（**与判定层同一个函数** ⇒ 口径一致）✓✓
* 「门槛层看得见吗」= 该行的 `is_gate` 是不是 True（`None` = 门槛层没写）✓✓
* 「必须吗」= 该行的 `level` 是不是 `must` ✓✓

## 用法 ✓✓

```bash
cd backend
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/e2_year_census.py \
  --probe "DW40=<绝对路径>/aijm_caliber_reqs.json" \
  --probe "留出集81=<绝对路径>/aijm_caliber_reqs.json"
```
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter, defaultdict
from typing import Any, Dict, List

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
if BACKEND not in sys.path:
    sys.path.insert(0, BACKEND)

from app.services.year_verify import parse_min_years  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description="E-2 靶子普查（只读）")
    ap.add_argument("--probe", action="append", required=True)
    ap.add_argument("--out", default="exp/holdout/e2_year_census.json")
    args = ap.parse_args()

    out_doc: Dict[str, Any] = {"口径": {
        "年限类要求": "parse_min_years(text) 抽得到 N（与判定层同一函数）",
        "must": "行的 level == 'must'",
        "门槛层看得见": "is_gate is True（None = 门槛层没写）",
        "纪律": "只统计、不改任何行为",
    }, "各样本集": [], "明细": []}

    grand = Counter()
    for spec in args.probe:
        if "=" not in spec:
            raise SystemExit(f"--probe 格式应为「样本集名=路径」：{spec}")
        name, path = spec.split("=", 1)
        with open(path, "r", encoding="utf-8") as fh:
            rows = json.load(fh)
        cnt = Counter()
        for r in rows:
            text = str(r.get("text") or "")
            n = parse_min_years(text)
            if n is None:
                continue
            cnt["年限类行"] += 1
            must = str(r.get("level") or "") == "must"
            gate = r.get("is_gate")
            gate_seen = gate is True
            if must:
                cnt["年限类 must 行"] += 1
                if gate_seen:
                    cnt["其中门槛层看得见"] += 1
                else:
                    cnt["其中门槛层看不见（is_gate 非 True）"] += 1
                key = "must|看得见" if gate_seen else "must|看不见"
                cnt[key] += 1
            else:
                cnt["年限类非 must 行"] += 1
            gs = str(r.get("gate_state") or "")
            cnt[f"gate_state={gs or '(空)'}"] += 1
            cnt[f"state={r.get('state')}"] += 1
            out_doc["明细"].append({
                "样本集": name, "组": r.get("组"), "req_code": r.get("req_code"),
                "要求": text, "抽到的 N": n, "level": r.get("level"),
                "is_gate": gate, "gate_state": r.get("gate_state"),
                "state": r.get("state"), "score": r.get("score"),
                "tag_name": r.get("tag_name"), "挂靠方式": r.get("挂靠方式"),
            })
        out_doc["各样本集"].append({"样本集": name, "产物": os.path.basename(path),
                                    "总行数": len(rows), **{k: v for k, v in cnt.items()}})
        grand.update(cnt)
        print(f"[普查] {name}: 总行 {len(rows)} · 年限类 {cnt['年限类行']} "
              f"(must {cnt['年限类 must 行']} / 非 must {cnt['年限类非 must 行']}) "
              f"· 其中门槛层看得见 {cnt['其中门槛层看得见']}、看不见 {cnt['其中门槛层看不见（is_gate 非 True）']}")

    out_doc["总账"] = dict(grand)
    out = args.out if os.path.isabs(args.out) else os.path.join(BACKEND, args.out)
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(out_doc, fh, ensure_ascii=False, indent=1)
    print(f"落盘：{out}")
    print(f"[总账] {json.dumps(out_doc['总账'], ensure_ascii=False)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
