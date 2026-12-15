"""**离线尺子的「上游输入」体检** ⇒ 缓存齐不齐，一眼看清 ✓✓

## 为什么需要它 ✓✓⚠️

`exp/caliber_probe.py`（DW40 / 留出集 / 锚定集的离线尺子）**走缓存、零模型调用** ✓✓
⇒ 它要的「要求集 / 证据集」在 `model_input_cache` 表里 ✓✓
⇒ ⇒ **那几行一没，它不会报错，而是「静默跳过组」** ⚠️⚠️
⇒ ⇒ 2026-12-16 22:45 清库就踩过这个坑（DW40 大面积跳过）⚠️⚠️
⇒ ⇒ 2026-12-17 00:1x 又踩了更隐蔽的一版（**行还在、但被换成了别的正本** ⇒ 尺子不复现）⚠️⚠️⚠️

⇒ ⇒ **这个脚本回答两个问题** ✓✓：
1. **齐不齐**（有没有行）⇒ 缺 ⇒ 用 `exp/restore_input_cache.py` 补 ✓✓
2. **是不是基线那份**（内容对不对）⇒ 用 `exp/compare_probe_runs.py` 比 ⇒ 不对 ⇒ 回基线 ✓✓

## 用法 ✓✓

```bash
cd backend
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe exp/check_cache_coverage.py
```

⚠️ **退出码** ✓✓：`0` = 全齐 · `1` = 有缺 ⇒ **先补缓存再跑尺子** ✓✓
（⚠️ 它只查「有没有」⇒ **「是不是基线那份」要靠 `compare_probe_runs.py`** ⚠️）
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from app.db.database import SessionLocal  # noqa: E402
from app.services.analysis import resume_hash  # noqa: E402
from app.services.input_cache import (  # noqa: E402
    load_jd_requirements,
    load_resume_evidences,
)
from app.services.structuring import jd_hash  # noqa: E402

SAMPLES = Path(__file__).resolve().parent / "samples"


def _resolve(manifest_dir: Path, path: str) -> Path:
    p = Path(path)
    return (p if p.is_absolute() else manifest_dir / p).resolve()


def main() -> None:
    manifests = sorted(SAMPLES.glob("manifest*.json"))
    if not manifests:
        print("[错] 找不到任何 manifest（exp/samples/manifest*.json）")
        sys.exit(1)

    s = SessionLocal()
    missing_total = 0
    rows = []
    try:
        for mf in manifests:
            data = json.loads(mf.read_text(encoding="utf-8"))
            inputs = data.get("inputs") or []
            if not inputs:
                rows.append((mf.name, 0, 0, "—"))
                continue
            md = mf.parent
            ok = miss = 0
            miss_names = []
            for item in inputs:
                jd_text = _resolve(md, item["jd"]).read_text(encoding="utf-8")
                cv_text = _resolve(md, item["resume"]).read_text(encoding="utf-8")
                has_jd = bool(load_jd_requirements(s, jd_hash(jd_text)))
                has_cv = bool(load_resume_evidences(s, resume_hash(cv_text)))
                if has_jd and has_cv:
                    ok += 1
                else:
                    miss += 1
                    miss_names.append(item.get("name", "?"))
            missing_total += miss
            rows.append((mf.name, ok, len(inputs), miss_names))
    finally:
        s.close()

    print("[体检] 离线尺子的上游输入（`model_input_cache`）覆盖情况 ✓✓")
    for name, ok, total, extra in rows:
        if total == 0:
            print(f"    {name:28} 无 inputs（跳过）")
            continue
        flag = "✅" if ok == total else "🔴"
        note = "" if ok == total else f"  缺：{', '.join(map(str, extra[:6]))}"
        print(f"    {flag} {name:28} {ok}/{total}{note}")

    if missing_total:
        print(f"\n[体检] 🔴 **共缺 {missing_total} 组** ⇒ 尺子会**静默跳过**它们 ⚠️⚠️"
              f" ⇒ 先跑 `exp/restore_input_cache.py` 补齐 ✓✓")
        sys.exit(1)
    print("\n[体检] ✅ **全齐** ✓✓ ⇒ 可以跑尺子"
          "（⚠️ 「是不是基线那份」另用 `exp/compare_probe_runs.py` 验 ✓✓）")


if __name__ == "__main__":
    main()
