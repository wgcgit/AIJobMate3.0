"""立项卡 D 的**取证脚本** —— 把判定层的「哪条证据、命中了哪些信号」摊开

## 为什么要有这个 ✓ ✓

立项卡 D（判定层语义绑定批）要治的 4 条假升，
根子都在**判定层的一条证据到底命中了什么**：

| 靶组 | 假升的样子 |
|---|---|
| 软件测试_04 | R19「熟悉接口测试」被「接口」二字喂到满足/5 |
| UI-UX设计_04 | R06/R07/R08 被「使用规范」喂到满足/4 |
| 软件测试_05 | R02/R05/R10 被「可用性测试」喂到满足/5 |
| 产品经理_05 | R01 被「需求评审」喂到满足/3 |

⇒ ⇒ 治法都是**在证据这一层抽证**：证据不带该要求要的语义 ⇒ 抽掉。
⇒ ⇒ 但**抽谁**必须**逐条看过简历原文**才敢下手 ⇒ 先把明细摊开 ✓ ✓。

## 本脚本做什么 ✓ ✓

1. 读 50 组锚定集的**缓存要求集/证据集**（零模型调用 ✓ ✓）
2. 跑**真链路**（`align_requirements` → `judge_requirement`）
3. 每条要求导出：**原文 / 能力名 / 层级 / 挂到的标签 / 命中了哪些证据 / 命中了哪些信号 / 证据原文**
   ⇒ ⇒ 抽证规则设计、误杀核查都拿它当底稿 ✓ ✓

## 用法 ✓ ✓

```bash
cd backend
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/dcard_judge_detail.py \\
  --out <输出目录>/judge_detail.json
```
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.db.database import SessionLocal  # noqa: E402
from app.services import alignment as alignment_mod  # noqa: E402
from app.services import judging as judging_mod  # noqa: E402
from app.services.analysis import resume_hash  # noqa: E402
from app.services.input_cache import (  # noqa: E402
    load_jd_requirements,
    load_resume_evidences,
)
from app.services.structuring import jd_hash  # noqa: E402
from app.services.vocabulary_loader import load_index  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description="立项卡 D 取证：判定层证据明细")
    ap.add_argument("--manifest", default="exp/samples/manifest_anchor50.json")
    ap.add_argument("--out", default=os.path.join(
        tempfile.gettempdir(), "aijm_Dcard", "judge_detail.json"))
    args = ap.parse_args()

    manifest_path = Path(args.manifest).resolve()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    base = manifest_path.parent

    db = SessionLocal()
    try:
        index = load_index(db, with_vectors=False)
    finally:
        db.close()

    rows: List[Dict[str, Any]] = []
    for item in manifest["inputs"]:
        name = item["name"]
        jd_text = (base / item["jd"]).read_text(encoding="utf-8")
        cv_text = (base / item["resume"]).read_text(encoding="utf-8")
        s = SessionLocal()
        try:
            reqs = load_jd_requirements(s, jd_hash(jd_text))
            evs = load_resume_evidences(s, resume_hash(cv_text))
        finally:
            s.close()
        if not reqs or not evs:
            print(f"[{name}] 无缓存，跳过", flush=True)
            continue

        alignment_mod.align_requirements(reqs, index)
        for r in reqs:
            out = judging_mod.judge_requirement(r, evs)
            matched = judging_mod.match_evidence(r, evs)
            rows.append({
                "组": name,
                "req_code": r.req_code,
                "text": r.text,
                "capability": r.capability,
                "level": r.level,
                "is_gate": bool(r.is_gate),
                "gate_state": out.gate_state,
                "state": out.state,
                "score": out.score,
                "hit_signal_count": out.hit_signal_count,
                "signals": list(r.signals or []),
                "命中": [
                    {
                        "ev": m.evidence.ev_code,
                        "role": m.evidence.role,
                        "quote": m.evidence.raw_quote,
                        "hits": list(m.hit_signals),
                        "recent": m.is_recent,
                        "stale": m.is_stale,
                    }
                    for m in matched
                ],
            })
        print(f"[{name}] {len(reqs)} 条要求已导出", flush=True)

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"共 {len(rows)} 条要求行 ⇒ {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
