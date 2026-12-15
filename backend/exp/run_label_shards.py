# -*- coding: utf-8 -*-
"""模型盲标 · **一组一档跑一遍**（只读 JD 与简历原文）✓✓

## 它干什么 ✓✓

给一组「JD × 简历」做**独立盲标**（四档 + 把握 + 一句话理由）⇒
产出 `exp/labels/inbox/<out>.json`（`{"labels": [...]}` 形状）⇒
⇒ 给 `exp/merge_label_shards.py` 拼通道正本用 ✓✓

## 盲标纪律（**红线**）✓✓

1. **只读 JD 原文与简历原文**两个文件 ⇒ **不许**读任何产品侧数据
   （分数 / 覆盖度 / 档位 / 判定包 / 评测报告 / 其它组的标注）✓✓
2. **一组一档** ⇒ **每组单独一次模型调用** ⇒ **不许**在同一次上下文里横跳多组 ✓✓
3. **不许逐字比对 JD 要求凑分** ⇒ 凭整体实质 ✓✓
4. **拿不准就 medium/low** ⇒ 犹豫本身是数据 ✓✓
5. **「不匹配」是兜底档，该打就打** ✓✓

⚠️ **性质**：这是**模型盲标**，**不是人工标注** ⇒
⇒ **可以当内部第二通道用**（跨通道稳健性）⇒
⇒ **不许对外当成「人工口径」承诺** ✓✓

## 用法 ✓✓

```bash
cd backend
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/run_label_shards.py \
  --manifest exp/samples/manifest_dw40.json \
  --round R1 --out exp/labels/inbox/dw40_r1.json \
  --model Minimax-M2.7 --workers 5
```

## 失败处理 ✓✓

* 单组失败（超时 / 非法档位 / JSON 解析不了）⇒ **重试 2 次** ⇒ 仍失败 ⇒
  **记进 `失败` 数组、继续跑别的组** ⇒ 结束时**明确报缺**（不猜、不补跑）✓✓
* **不把失败写成档位** ⇒ 正本拼接时若缺组会**硬停** ✓✓
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, List, Optional

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)

BANDS = ("优秀", "良好", "一般", "不匹配")
CONFIDENCE = ("high", "medium", "low")

SYSTEM = """你是资深招聘与技术面试官，负责判断「简历」与「岗位 JD」的**总体匹配档位**。

## 你的任务 ✓✓
只读下面这份 **JD 原文**与**简历原文**，给出**一个**总体匹配档位（优秀/良好/一般/不匹配）、
一个把握度（high/medium/low）、以及**一句话**理由。

## 四档定义（**逐字照用**）✓✓
| 档位 | 一句话画像 |
|---|---|
| 优秀 | 核心栈逐条被证明 + 硬性门槛（年限/学历）全满足 + 有量化结果（这个人我立刻约面） |
| 良好 | 核心栈大多被证明、门槛满足，少量次要项缺证或偏弱（值得约，重点面几个点） |
| 一般 | 有相关背景但核心要求缺证明显，或资深度差一截（背景沾边，匹配存疑） |
| 不匹配 | 岗位族对不上，或硬性门槛明显不满足（明显不合适） |

## 两个自检问题（每组心里过一遍）✓✓
1. 简历的**最强证据**能不能直接支撑 JD 的**核心要求**？（能 ⇒ 至少「良好」）
2. JD 的**硬性门槛**（年限/学历/证书）简历过不过？（不过 ⇒ 至少「一般」以下）

## 纪律 ✓✓
* **只按这份 JD 与这份简历的实质内容判**，不按组名、不按编号 ✓✓
* **不许逐字比对 JD 要求凑分** ⇒ 凭整体实质 ✓✓
* **「不匹配」是兜底档，该打就打** ⇒ 把不相干的简历说成「一般」是最伤校准的错误 ✓✓
* **把握拿不准就填 medium 或 low** ⇒ 犹豫本身是数据 ✓✓
"""

SCHEMA = """{
  "band": "优秀 | 良好 | 一般 | 不匹配（只能四选一）",
  "confidence": "high | medium | low",
  "why": "一句话理由（不超过 60 字，只讲实质内容）"
}"""


def _read(path: str) -> str:
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def _norm_band(raw: Any) -> Optional[str]:
    if not isinstance(raw, str):
        return None
    t = raw.strip()
    for b in BANDS:
        if t == b:
            return b
    # 容错：模型偶尔带解释或空格
    for b in BANDS:
        if b in t:
            return b
    return None


def _norm_conf(raw: Any) -> str:
    if isinstance(raw, str):
        t = raw.strip().lower()
        for c in CONFIDENCE:
            if c in t:
                return c
    return "medium"


def main() -> int:
    ap = argparse.ArgumentParser(description="模型盲标：一组一档跑一遍（只读 JD 与简历原文）")
    ap.add_argument("--manifest", required=True, help="清单（inputs: name/jd/resume）")
    ap.add_argument("--round", required=True, help="轮次标签（R1 / R2 …）")
    ap.add_argument("--out", required=True, help="落盘路径（exp/labels/inbox/…）")
    ap.add_argument("--model", default=None, help="覆盖模型名（默认用配置里的）")
    ap.add_argument("--workers", type=int, default=5)
    ap.add_argument("--timeout", type=int, default=120)
    ap.add_argument("--retries", type=int, default=2)
    ap.add_argument("--base-dir", default=None, help="JD/简历 的基准目录（默认清单同级）")
    args = ap.parse_args()

    man = json.load(open(args.manifest, encoding="utf-8"))
    base = args.base_dir or os.path.dirname(os.path.abspath(args.manifest))

    if args.model:
        from app.core.config import settings
        settings.LLM_MODEL = args.model

    from app.services.llm import LLMClient

    llm = LLMClient()
    items = man["inputs"]

    def one(it: Dict[str, Any]) -> Dict[str, Any]:
        name = it["name"]
        jd = _read(os.path.join(base, it["jd"]))
        cv = _read(os.path.join(base, it["resume"]))
        user = (f"## 岗位 JD 原文\n\n{jd}\n\n## 简历原文\n\n{cv}\n\n"
                f"## 请只回答这一个组的档位（组编号 {name} 不含任何信息，不要据此推断）")
        last = ""
        for attempt in range(args.retries + 1):
            try:
                out = llm.chat_json(SYSTEM, user, schema_hint=SCHEMA,
                                    temperature=0.0, timeout=args.timeout)
                band = _norm_band((out or {}).get("band"))
                if band is None:
                    last = f"非法档位：{(out or {}).get('band')!r}"
                    continue
                return {"name": name, "band": band,
                        "confidence": _norm_conf((out or {}).get("confidence")),
                        "seen_score": False,
                        "why": str((out or {}).get("why") or "")[:200],
                        "_轮次": args.round}
            except Exception as e:  # noqa: BLE001
                last = f"{type(e).__name__}: {e}"
                time.sleep(1.5 * (attempt + 1))
        return {"name": name, "_失败": last, "_轮次": args.round}

    results: List[Dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        for i, r in enumerate(pool.map(one, items), 1):
            results.append(r)
            mark = "✓" if "band" in r else "✗"
            print(f"  [{mark}] {i}/{len(items)} {r['name']} "
                  f"{r.get('band') or r.get('_失败')}", flush=True)

    ok = [r for r in results if "band" in r]
    bad = [r for r in results if "band" not in r]
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump({"labels": ok, "失败": bad,
                   "轮次": args.round, "模型": args.model or "(配置默认)"},
                  fh, ensure_ascii=False, indent=1)
    print(f"\n完成 {len(ok)} / {len(items)} 组，失败 {len(bad)} 组")
    if bad:
        print("失败清单：")
        for r in bad:
            print(f"  - {r['name']}：{r['_失败']}")
    print(f"落盘：{args.out}")
    return 0 if not bad else 2


if __name__ == "__main__":
    raise SystemExit(main())
