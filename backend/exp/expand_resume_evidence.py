# -*- coding: utf-8 -*-
"""扩样 · **给新简历做证据抽取并写进模型输入缓存**（每份 1 次 chat）✓✓

## 为什么要有这个脚本 ✓✓

`exp/expand_structure_jd.py` 只管**新 JD 的结构化** ✓✓
⇒ 而**证据是按简历缓存的**（`model_input_cache` 的 `KIND_RESUME_EVIDENCES`，
键 = `resume_hash`）⇒ ⇒ **新简历必须自己抽一次证据**，否则探针会**跳过这组** ✓✓

⚠️ **只缓存模型真跑出来的**（与 `persistence.py` 同款纪律：降级兜底不进缓存）✓✓
⇒ ⚠️ **兜底空集一律不写缓存** ⇒ 否则这份简历以后永远不再抽证 ✓ ✗

## 用法 ✓✓

```bash
cd backend
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/expand_resume_evidence.py \
  --resume exp/samples/resume_21_dw_dev.txt exp/samples/resume_22_dw_gov.txt
```
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any, Dict, List

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)


def _read(path: str) -> str:
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def main() -> int:
    ap = argparse.ArgumentParser(description="扩样：给新简历做证据抽取并写进模型输入缓存")
    ap.add_argument("--resume", nargs="+", required=True, help="简历文本文件路径（可多个）")
    ap.add_argument("--out", default=os.path.join(BACKEND, "exp", "samples",
                                                  "expand_resume_evidence.json"))
    args = ap.parse_args()

    from app.db.database import SessionLocal
    from app.services.analysis import resume_hash
    from app.services.evidence import extract_evidence
    from app.services.input_cache import (load_resume_evidences,
                                          store_resume_evidences)
    from app.services.llm import LLMClient

    llm = LLMClient()
    report: List[Dict[str, Any]] = []
    for path in args.resume:
        text = _read(path)
        h = resume_hash(text)
        db = SessionLocal()
        try:
            cached = load_resume_evidences(db, h)
            if cached:
                print(f"[跳过] {os.path.basename(path)} 已有缓存（{len(cached)} 条证据）⇒ 0 次调用")
                report.append({"resume": os.path.basename(path),
                               "证据数": len(cached), "状态": "已缓存"})
                continue
            try:
                evidences, notes = extract_evidence(text, llm)
            except Exception as e:  # noqa: BLE001
                print(f"[失败] {os.path.basename(path)}：{type(e).__name__} {e}")
                report.append({"resume": os.path.basename(path),
                               "状态": "失败", "错误": str(e)[:200]})
                continue
            if not evidences:
                # ⚠️ **兜底空集不写缓存** ⇒ 以后还能重试 ✓✓
                print(f"[空] {os.path.basename(path)}：没抽到证据 ⇒ **不写缓存**（可重试）")
                report.append({"resume": os.path.basename(path),
                               "证据数": 0, "状态": "空（不写缓存）",
                               "异常": notes[:2]})
                continue
            store_resume_evidences(db, h, evidences)
            db.commit()
            print(f"[完成] {os.path.basename(path)}：抽取 {len(evidences)} 条证据 ⇒ **1 次调用** ⇒ 已写缓存")
            if notes:
                print(f"        异常日志 {len(notes)} 条：{notes[:2]}")
            report.append({"resume": os.path.basename(path),
                           "证据数": len(evidences), "状态": "已抽取"})
        finally:
            db.close()

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump({"说明": "扩样：新简历的证据抽取台账（**真身是缓存**，本文件只是台账）✓✓",
                   "简历": report}, fh, ensure_ascii=False, indent=1)
    print(f"台账已写：{args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
