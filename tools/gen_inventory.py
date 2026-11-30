"""把两份测试清单导出成 markdown 片段 —— **生成，不是手抄** ✓ ✓

**为什么生成** ✓ —— 312 项用例**手抄必然抄漏** ✓ ✗
→ 抄漏的那几条**就当它不存在** ✓ ✗ → 清单骗人 ✓ ✗
→ 所以**每次跑都重新生成** ✓ ✓ → 清单永远是**真的** ✓ ✓。

用法 ✓：
```bash
cd AIJobMate3.0 && python tools/gen_inventory.py
```
"""
from __future__ import annotations

import io
import json
import os
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
BACKEND = REPO / "backend"
FRONTEND = REPO / "frontend"


def backend_tests() -> list[tuple[str, str, str]]:
    """(文件, 类, 用例名) ✓ ✓"""
    py = BACKEND / ".venv" / "Scripts" / "python.exe"
    out = subprocess.run(
        [str(py), "-m", "pytest", "--collect-only", "-q"],
        cwd=BACKEND, capture_output=True, text=True, encoding="utf-8", errors="replace",
    ).stdout
    rows = []
    for line in out.splitlines():
        if "::" not in line:
            continue
        parts = line.split("::")
        if len(parts) == 3:
            f, cls, name = parts
        elif len(parts) == 2:
            f, cls, name = parts[0], "—", parts[1]
        else:
            continue
        rows.append((f.replace("\\", "/"), cls, name))
    return rows


def frontend_tests() -> list[tuple[str, str, str]]:
    """(文件, describe 块, 用例名) ✓ ✓"""
    tmp = REPO / "tools" / ".cache" / "fe_tests.json"
    tmp.parent.mkdir(exist_ok=True)
    subprocess.run(
        ["npx", "vitest", "run", "--reporter=json", f"--outputFile={tmp}"],
        cwd=FRONTEND, capture_output=True, text=True,
        # ⚠️ **Windows 上 `npx` 是 `npx.cmd`** ✓ ✓ —— 直接 spawn 找不到 ✓ ✗
        shell=True,
    )
    data = json.loads(tmp.read_text(encoding="utf-8"))
    base = (str(FRONTEND).replace("\\", "/") + "/")
    rows = []
    for f in data.get("testResults", []):
        name = f.get("name", "").replace("\\", "/")
        if base in name:
            name = name.split(base, 1)[1]
        for a in f.get("assertionResults", []):
            full = a.get("fullName") or a.get("title") or ""
            # fullName 形如 "describe > it" —— 拆成两段 ✓
            if " > " in full:
                cls, title = full.split(" > ", 1)
            else:
                cls, title = "—", full
            rows.append((name, cls, title))
    return rows


def main() -> int:
    be = backend_tests()
    fe = frontend_tests()

    out = io.open(REPO / "tools" / ".cache" / "inventory.md", "w", encoding="utf-8")

    out.write(f"### 后端 {len(be)} 项（pytest）\n\n")
    out.write("| 文件 | 测试类 | 用例 |\n|---|---|---|\n")
    for f, c, n in be:
        out.write(f"| `{f}` | `{c}` | {n} |\n")

    out.write(f"\n### 前端 {len(fe)} 项（vitest）\n\n")
    out.write("| 文件 | describe | 用例 |\n|---|---|---|\n")
    for f, c, n in fe:
        out.write(f"| `{f}` | {c} | {n} |\n")

    out.close()
    print(f"后端 {len(be)} 项 / 前端 {len(fe)} 项 → tools/.cache/inventory.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
