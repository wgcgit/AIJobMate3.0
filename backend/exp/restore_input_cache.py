r"""把备份里的**模型输入缓存**恢复回库（离线评估台子的上游输入） ✓✓

## 为什么需要它 ✓✓

`exp/caliber_probe.py`（DW40 / 留出集的离线尺子）**走缓存、零模型调用** ✓✓
⇒ 它要的「要求集 / 证据集」在 `model_input_cache` 表里 ✓✓
⇒ ⇒ **2026-12-16 22:45 那次清库把缓存一起清了** ⇒ ⇒ 离线台子会**大面积跳过组**（不是报错，是没样本）⚠️

⇒ 这个脚本从备份里**只恢复缓存表** ✓✓

## 两种模式 ✓✓

| 模式 | 行为 | 用在哪 |
|---|---|---|
| 默认 | **只补缺行** ⇒ **不碰已有的正本** | 恢复离线尺子的上游输入，同时保住刚跑出来的正本 ✓✓ |
| `--force` | **全部覆盖成备份里的那份** ⇒ **回到基线状态** | 备份就是**尺子基线**时用（见下）⚠️ |

## ⚠️ 什么时候必须 `--force` ✓✓⚠️

**只要某个 JD/简历的缓存行被换过，尺子记录的读数就不再复现** ✓✗
⇒ 判据：**备份里的那份 = 记录在案的基线** ⇒ （可用
`%TEMP%\aijm_dw\off\aijm_caliber_reqs.json` 的逐条文案比对确认 ✓✓）
⇒ 例：2026-12-16 23:31 重灌验收样本时，`jd_15_dw` 与三份验收简历的行被**新跑出来的**
（23 条）换掉了 ⇒ 而 DW40 基线用的是**25 条**那份 ⇒ ⇒ **DW40 40 组里有 20 组的上游输入变了**
⇒ ⇒ 记录在案的读数（一致率 0.550 / 假升 13 …）**不复现** ⇒ ⇒ 那些数字是**签字页下一刀提案的证据基础**
⇒ ⇒ **必须 `--force` 回到基线** ⇒ ⇒ 然后重跑验收样本（缓存命中 ⇒ 只跑判定）⇒ 三方一致 ✓✓

## 用法 ✓✓

```bash
# 只补缺行
AIJM_BACKUP=<business_backup.json> ./.venv/Scripts/python.exe exp/restore_input_cache.py

# 全部覆盖成基线
AIJM_BACKUP=<business_backup.json> ./.venv/Scripts/python.exe exp/restore_input_cache.py --force
```
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.db.database import SessionLocal  # noqa: E402
from app.models.cache import ModelInputCache  # noqa: E402


def main() -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass

    force = "--force" in sys.argv
    backup = os.environ.get("AIJM_BACKUP", "")
    if not backup:
        print("[错] 请用环境变量给备份路径：AIJM_BACKUP=<business_backup.json>")
        sys.exit(1)
    path = Path(backup)
    if not path.is_file():
        print(f"[错] 备份不在：{path}")
        sys.exit(1)

    data = json.loads(path.read_text(encoding="utf-8"))
    block = data.get("model_input_cache") or {}
    columns = block.get("columns") or []
    rows = block.get("rows") or []
    idx = {name: i for i, name in enumerate(columns)}

    s = SessionLocal()
    try:
        added = overwritten = skipped = 0
        for row in rows:
            kind = row[idx["kind"]]
            content_hash = row[idx["content_hash"]]
            payload = row[idx["payload"]]
            payload = json.loads(payload) if isinstance(payload, str) else payload
            existing = (
                s.query(ModelInputCache)
                .filter(ModelInputCache.kind == kind,
                        ModelInputCache.content_hash == content_hash)
                .first()
            )
            if existing is None:
                s.add(ModelInputCache(kind=kind, content_hash=content_hash,
                                      payload=payload))
                added += 1
            elif force:
                existing.payload = payload
                overwritten += 1
            else:
                skipped += 1
        s.commit()
        total = s.query(ModelInputCache).count()
        print(f"[恢复] 新增 {added} · 覆盖 {overwritten} · 跳过 {skipped} "
              f"· 现共 {total} 行（force={force}） ✓✓")
    finally:
        s.close()


if __name__ == "__main__":
    main()
