"""把「测试基线与缺口」文档**装配**出来 ✓ ✓

**为什么装配而不是手写** ✓ ——
清单有三百多行 ✓ ✗ → **手抄必然抄漏** ✓ ✗
→ 抄漏的那几条**就当它不存在** ✓ ✗ → 清单骗人 ✓ ✗
→ 所以**每次跑都重新生成** ✓ ✓ → 清单永远是**真的** ✓ ✓。

⚠️ **装配不手写正文** ✓ ✓ —— 正文（映射表、缺口分析）**人手写** ✓ ✓
→ 那是**判断** ✓ ✗ → 生成器**生成不了** ✓ ✗ → 只能人写 ✓ ✓。
"""
from __future__ import annotations

import datetime
import io
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
OUT = REPO / "docs" / "superpowers" / "specs" / "2026-11-30-v3.1-测试基线与缺口.md"
TEMPLATE = REPO / "tools" / "baseline_template.md"


def main() -> int:
    subprocess.run(
        [sys.executable, str(REPO / "tools" / "gen_inventory.py")],
        cwd=REPO, check=True,
    )
    inv = io.open(REPO / "tools" / ".cache" / "inventory.md", encoding="utf-8").read()
    tpl = io.open(TEMPLATE, encoding="utf-8").read()

    m = re.search(r"### 后端 (\d+) 项", inv)
    be = int(m.group(1)) if m else 0
    m = re.search(r"### 前端 (\d+) 项", inv)
    fe = int(m.group(1)) if m else 0

    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")

    body = tpl.replace("{{INVENTORY}}", inv.strip())
    body = body.replace("{{BE_COUNT}}", str(be))
    body = body.replace("{{FE_COUNT}}", str(fe))
    body = body.replace("{{TOTAL_COUNT}}", str(be + fe))
    body = body.replace("{{GENERATED_AT}}", now)

    OUT.write_text(body, encoding="utf-8")
    print(f"→ {OUT}（后端 {be} / 前端 {fe} / 合计 {be + fe}）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
