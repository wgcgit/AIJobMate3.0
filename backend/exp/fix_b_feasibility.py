# -*- coding: utf-8 -*-
"""**修法 B 的可行性体检**（只读）⇒ 「信号族相关性校验」到底能治多少行 ✓✓

## 它回答什么 ✓✓

修法 B = 「要求命中的**信号族** 与 **标签自身的信号族** 无交集 ⇒ 错域 ⇒ 降级或改挂」⇒
⇒ **三个必须先查清的问题**（否则签了字才发现 B 治不了）✓✓：

1. **覆盖率**：多少行**根本没有信号依据**可判？（要求文本不触发任何已声明语义 ⇒ B 无从下手）
2. **命中率**：在有信号依据的行里，B 会**判为错域**多少行？
3. **误伤风险**：B 判为错域的那些行里，有多少其实是**族对不该动**的？（拿 §15 的人工初版判定当对照）

⇒ ⇒ **只统计、不改任何行为** ✓✓

## ⚠️ 口径说明（重要）✓✓

* 「要求命中的语义」：**按 `@requirement_signals` 的触发信号 + 排除信号**算，**与判定层抽证的旗无关**
  （抽证是「**证据**侧」的过滤；B 是「**挂靠**侧」的校验 ⇒ 两件事）⇒ ⇒ 因此这里**不读 `JUDGE_SEMANTIC_BINDING`** ✓✓
* 「标签自身的信号」= 覆盖文件里**该标签名**下的信号词表 ✓✓
* 「语义族」= 该语义声明的**证据侧信号**（它代表这条要求真正要的语义）✓✓

## 用法 ✓✓

```bash
cd backend
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/fix_b_feasibility.py \
  --probe "DW40=<绝对路径>/aijm_dw/off/aijm_caliber_reqs.json" \
  --probe "留出集81=<绝对路径>/aijm_ab/off_holdout/aijm_caliber_reqs.json" \
  --out exp/holdout/fix_b_feasibility.json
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

#: 覆盖文件（标签信号 + 要求侧信号段）✓✓
OVERRIDES = os.path.join(BACKEND, "app", "data", "tag_signal_overrides.json")
REQUIREMENT_SIGNALS_KEY = "@requirement_signals"

#: 命中状态的行（= 实跑报告 §8.1 口径）✓✓
HIT_STATES = ("满足", "部分满足")


def load_overrides() -> Tuple[Dict[str, List[str]], Dict[str, Dict[str, Any]]]:
    with open(OVERRIDES, "r", encoding="utf-8") as fh:
        raw = json.load(fh)
    tag_signals: Dict[str, List[str]] = {}
    req_signals: Dict[str, Dict[str, Any]] = {}
    for key, val in raw.items():
        if key == REQUIREMENT_SIGNALS_KEY:
            if not isinstance(val, dict):
                raise ValueError(f"{REQUIREMENT_SIGNALS_KEY!r} 必须是对象")
            req_signals = val
        elif isinstance(val, list):
            tag_signals[key] = [str(x) for x in val]
    return tag_signals, req_signals


def triggered_semantics(text: str, req_signals: Dict[str, Dict[str, Any]]) -> List[str]:
    """要求文本命中了哪些语义（**与抽证旗无关**）✓✓"""
    hits: List[str] = []
    for name, spec in req_signals.items():
        trig = spec.get("触发信号") or []
        excl = spec.get("排除信号") or []
        if not trig:
            continue
        if not any(t and t in text for t in trig):
            continue
        if any(x and x in text for x in excl):
            continue
        hits.append(name)
    return hits


def semantic_evidence_signals(name: str, req_signals: Dict[str, Dict[str, Any]]) -> List[str]:
    spec = req_signals.get(name) or {}
    return [str(x) for x in (spec.get("证据侧信号") or [])]


def load_rows(path: str) -> List[Dict[str, Any]]:
    with open(path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, list):
        raise SystemExit(f"探针产物不是行列表：{path}")
    return data


def main() -> int:
    ap = argparse.ArgumentParser(description="修法 B 的可行性体检（只读）")
    ap.add_argument("--probe", action="append", required=True)
    ap.add_argument("--out", default="exp/holdout/fix_b_feasibility.json")
    args = ap.parse_args()

    tag_signals, req_signals = load_overrides()
    #: 人工初版判定（§15）⇒ 拿来当「族对不该动」的对照 ⇒ 只取显式判过的词 ✓✓
    from anchor_word_census import REVIEW  # noqa: E402

    samples: List[Dict[str, Any]] = []
    overall = Counter()
    detail: List[Dict[str, Any]] = []

    for spec in args.probe:
        if "=" not in spec:
            raise SystemExit(f"--probe 格式应为「样本集名=路径」：{spec}")
        name, path = spec.split("=", 1)
        rows = load_rows(path)
        cnt = Counter()
        for r in rows:
            if str(r.get("挂靠方式") or "") != "name":
                continue
            if str(r.get("state") or "") not in HIT_STATES:
                continue
            cnt["取到行数"] += 1
            text = str(r.get("text") or "")
            tag = str(r.get("tag_name") or "")
            word = str(r.get("挂靠依据") or "")
            sems = triggered_semantics(text, req_signals)
            if not sems:
                cnt["无信号依据（不可判）"] += 1
                verdict = "不可判"
                why = "要求文本不触发任何已声明语义 ⇒ B 无信号依据"
            else:
                # 语义族 = 这些语义的证据侧信号；标签自身的信号 = 覆盖文件里该标签的信号
                fam: set = set()
                for s in sems:
                    fam.update(semantic_evidence_signals(s, req_signals))
                own = set(tag_signals.get(tag) or [])
                if own & fam:
                    cnt["有信号依据且信号相交（不判错域）"] += 1
                    verdict = "不判错域"
                    why = f"标签信号 ∩ 语义族 ≠ ∅（{len(own & fam)} 个信号）"
                else:
                    cnt["有信号依据且零相交（B 判错域）"] += 1
                    verdict = "判错域"
                    why = f"标签信号 ∩ 语义族 = ∅（语义 {len(sems)} 个 · 标签信号 {len(own)} 个）"
            overall[verdict] += 1
            rev = REVIEW.get(word)
            detail.append({
                "样本集": name, "组": r.get("组"), "依据词": word,
                "标签": tag, "标签族": r.get("tag_family"),
                "要求": text[:60], "命中语义": sems, "B 判定": verdict,
                "理由": why, "人工初版判定": (rev or {}).get("判定", "未判读"),
            })

        total = cnt["取到行数"]
        samples.append({
            "样本集": name, "产物": os.path.basename(path),
            "取到行数": total,
            "无信号依据（不可判）": cnt["无信号依据（不可判）"],
            "B 判错域": cnt["有信号依据且零相交（B 判错域）"],
            "B 不判错域": cnt["有信号依据且信号相交（不判错域）"],
            "覆盖率": round((total - cnt["无信号依据（不可判）"]) / total, 4) if total else None,
        })
        print(f"[体检] {name}: 取到 {total} 行 · 无信号依据 {cnt['无信号依据（不可判）']} · "
              f"B 判错域 {cnt['有信号依据且零相交（B 判错域）']} · "
              f"B 不判 {cnt['有信号依据且信号相交（不判错域）']}")

    # ---- 与人工初版判定对照（估误伤）✓✓ ----
    cross = Counter()
    for d in detail:
        if d["人工初版判定"] == "未判读":
            continue
        cross[(d["B 判定"], d["人工初版判定"])] += 1

    doc = {
        "口径": {
            "要求命中语义": "按 `@requirement_signals` 的触发/排除信号算（**与抽证旗无关** ⇒ B 是挂靠侧的校验）",
            "标签自身信号": "覆盖文件里该标签名下的信号词表",
            "B 判错域的条件": "标签自身信号 ∩ 语义族（语义声明的证据侧信号）= ∅",
            "纪律": "**只统计、不改任何行为** ⇒ 生产逐位不变",
        },
        "各样本集": samples,
        "总账": {
            "取到行数": overall["不可判"] + overall["不判错域"] + overall["判错域"],
            "无信号依据（不可判）": overall["不可判"],
            "B 判错域": overall["判错域"],
            "B 不判错域": overall["不判错域"],
        },
        "与人工初版对照": {
            "说明": "**只统计人工显式判过的词** ⇒ 用来估 B 的误伤面 ⚠️",
            "交叉表": {f"{a}|{b}": v for (a, b), v in sorted(cross.items())},
        },
        "明细": detail,
    }

    out = args.out if os.path.isabs(args.out) else os.path.join(BACKEND, args.out)
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=1)
    print(f"落盘：{out}")
    print(f"[总账] {json.dumps(doc['总账'], ensure_ascii=False)}")
    print(f"[对照] {json.dumps(doc['与人工初版对照']['交叉表'], ensure_ascii=False)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
