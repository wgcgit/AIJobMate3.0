"""扩样 · **给新 JD 做结构化并写进模型输入缓存**（每份 1 次 chat）✓✓

为什么需要这个脚本（立项卡 J 的实测修正）：
  - 宇宙 200 对里的 **层 A 28 组 / 层 B 20 组已被锚定集 50 + 留出集 60 采尽** ⇒
    **那 90 对「零调用」的剩余组合全是层 C（C<0.40）⇒ 对补层 A 一点用没有** ⚠️
  - ⇒ **补层 A 只能靠新文本** ⇒ 而**新 JD 的结构化必须真调一次模型**（探针只读缓存、不会自己结构化）✓✓
  - ⇒ 本脚本按**产品同款路径**做一次结构化并写缓存：
    `app.services.structuring.structure_jd`（模型产出）⇒ `store_jd_requirements`（写 `model_input_cache`）✓✓
  - ⚠️ **只缓存模型跑出来的**（与 `persistence.py` 同款纪律：降级兜底结果**不进缓存**）✓✓
  - ⚠️ **缓存的是「对齐前」的那一份**（与 `input_cache.py` 的纪律同款）✓✓

用法：
    PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/expand_structure_jd.py \
        --jd exp/samples/jd_06_payment.txt exp/samples/jd_07_content.txt
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter
from typing import Any, Dict, List

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)

SAMPLES = os.path.join(BACKEND, "exp", "samples")


def _read(path: str) -> str:
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def main() -> int:
    ap = argparse.ArgumentParser(description="扩样：给新 JD 做结构化并写进模型输入缓存")
    ap.add_argument("--jd", nargs="+", required=True, help="JD 文本文件路径（可多个）")
    ap.add_argument("--out", default=os.path.join(SAMPLES, "expand_structured.json"))
    args = ap.parse_args()

    from app.db.database import SessionLocal
    from app.services.input_cache import store_jd_requirements
    from app.services.llm import LLMClient
    from app.services.structuring import jd_hash, structure_jd

    llm = LLMClient()
    report: List[Dict[str, Any]] = []
    for path in args.jd:
        jd_text = _read(path)
        h = jd_hash(jd_text)
        db = SessionLocal()
        try:
            from app.services.input_cache import load_jd_requirements
            cached = load_jd_requirements(db, h)
            if cached:
                print(f"[跳过] {os.path.basename(path)} 已有缓存（{len(cached)} 条要求）⇒ 0 次调用")
                report.append({"jd": os.path.basename(path), "要求数": len(cached), "状态": "已缓存"})
                continue
            reqs, notes = structure_jd(jd_text, llm)
            store_jd_requirements(db, h, reqs)
            db.commit()
            lv = Counter(r.level for r in reqs)
            gates = sum(1 for r in reqs if r.is_gate)
            print(f"[完成] {os.path.basename(path)}：结构化 {len(reqs)} 条要求"
                  f"（must {lv.get('must', 0)} / core {lv.get('core', 0)} /"
                  f" nice {lv.get('nice', 0)} / plus {lv.get('plus', 0)}，硬门槛 {gates} 条）"
                  f" ⇒ **1 次调用** ⇒ 已写缓存")
            if notes:
                print(f"        异常日志 {len(notes)} 条：{notes[:2]}")
            report.append({"jd": os.path.basename(path), "要求数": len(reqs),
                           "level": dict(lv), "硬门槛": gates, "状态": "已结构化"})
        finally:
            db.close()
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump({"说明": "扩样：新 JD 的结构化结果摘要（**真身是缓存**，本文件只是台账）✓✓",
                   "生成时间": "2026-12-15", "JD": report}, fh, ensure_ascii=False, indent=1)
    print(f"台账已写：{args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
