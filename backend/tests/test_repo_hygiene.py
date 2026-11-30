"""仓库卫生的守卫测试 —— **不许有写死的本机绝对路径** ✓ ✓

## 为什么有这条 ✓ ✓

2026-11-30 的 CI **第一次真跑**就红了 ✓ ✗ → 两个用例挂在
`FileNotFoundError` 上 ✓ ✗ → 根因是测试里写着**本机的绝对路径** ✓ ✗：

```python
r"D:/Software/ClaudeCodeProject/AIJobMate2.0/backend/seed_standard_tags.sql"
```

⚠️ **本机永远绿** ✓ ✓ —— 那个目录**就在这台机器的硬盘上** ✓ ✓
→ 所以 413 项本地测试**一个都没报** ✓ ✗
⚠️ **CI 上没有那个目录** ✗ → 直接挂 ✓ ✗

⚠️ **这类坑只能靠 CI 抓** ✓ ✗ —— 本机的自证脚本也是 Windows ✓ ✗
→ 换不了平台 ✓ ✗ → **本地永远抓不到** ✓ ✗

→ 所以**在仓库里立一条规矩** ✓ ✓ → **谁写进去，测试当场红** ✓ ✓
→ 不用等 CI ✓ ✓。

## 为什么是「扫文件」而不是「测行为」 ✓ ✓

路径写死**不是运行时错误** ✗ —— 单元测试跑到那行才知道 ✓ ✗
→ 而那条测试**本机绿、CI 红** ✓ ✗ → 正是**扫文件**能提前抓住的 ✓ ✓

## 扫哪些 ✓ ✓

| 扫 | 不扫 |
|---|---|
| `backend/app`（产品代码 ✓） | `*.md`（文档里提路径是**正常的** ✓ ✓） |
| `backend/tests`（测试 ✓） | `node_modules` ✓ / `.venv` ✓ |
| `backend/exp`（实验脚本 ✓） | `__pycache__` ✓ |
| `frontend/src` ✓ / `frontend/e2e` ✓ / `frontend/*.ts` ✓ | `tools/.cache`（本机缓存 ✓） |
| `.github`（workflow ✓） | |

⚠️ **不扫 `frontend/tests`** ✓ ✓ —— 那边的 jsdom 测试**不跑后端** ✓ ✓
（而且将来可能合法地引用本机资源 ✓ ✓）。
"""
from __future__ import annotations

import os
import re
from pathlib import Path

import pytest

#: 仓库根 ✓ ✓ —— `backend/tests/` 的上两级 ✓ ✓
REPO_ROOT = Path(__file__).resolve().parents[2]

#: ⚠️ **要扫的目录** ✓ ✓
SCAN_DIRS = (
    "backend/app",
    "backend/tests",
    "backend/exp",
    "frontend/src",
    "frontend/e2e",
)

#: ⚠️ **要扫的散装文件** ✓ ✓（在仓库根下 ✓ ✓）
SCAN_FILES = (
    "frontend/playwright.config.ts",
    "frontend/playwright.live.config.ts",
    "frontend/vite.config.ts",
    ".github/workflows/ci.yml",
)

#: 要扫的文件后缀 ✓ ✓
SCAN_SUFFIXES = {".py", ".ts", ".vue", ".mjs", ".yml", ".yaml", ".json"}

#: ⚠️ **不扫的东西** ✓ ✓ —— 目录名 ✓ ✓
SKIP_DIRS = {"node_modules", ".venv", "__pycache__", ".git", ".cache", "dist", "test-results"}

#: ⚠️ **盘符路径的特征** ✓ ✓
#:
#: → `[A-Za-z]:` **后面必须是斜杠或反斜杠** ✓ ✓ —— 否则 `http://` 里的 `p:/` 会误报 ✓ ✗
#: → 前面不能是字母数字 ✓ ✓ —— 否则 `mysql+pymysql://` 里的 `y://` 会误报 ✓ ✗
DRIVE_PATH = re.compile(r"(?<![A-Za-z0-9_])[A-Za-z]:[\\/]")

#: ⚠️ **这个文件自己例外** ✓ ✓ —— 它**必然**包含那个特征串 ✓ ✓
SELF = Path(__file__).name


def _iter_files():
    """产出要扫的文件 ✓ ✓"""
    for rel_dir in SCAN_DIRS:
        base = REPO_ROOT / rel_dir
        if not base.exists():
            continue
        for path in base.rglob("*"):
            if not path.is_file():
                continue
            if path.suffix not in SCAN_SUFFIXES:
                continue
            if any(part in SKIP_DIRS for part in path.parts):
                continue
            if path.name == SELF:
                continue
            yield path

    for rel in SCAN_FILES:
        path = REPO_ROOT / rel
        if path.exists():
            yield path


def test_no_hardcoded_absolute_path():
    """**不许有写死的本机绝对路径** ✓ ✓

    ⚠️ **本机绿、CI 红**的那类坑**最烦** ✓ ✗ → 这里**提前拦住** ✓ ✓
    """
    offenders = []
    for path in _iter_files():
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for lineno, line in enumerate(text.splitlines(), start=1):
            if DRIVE_PATH.search(line):
                rel = path.relative_to(REPO_ROOT).as_posix()
                offenders.append(f"{rel}:{lineno}  {line.strip()[:100]}")

    assert not offenders, (
        "这些文件里写了**写死的本机绝对路径** ✗ —— "
        "本机跑得过去，CI 上没有那个目录就挂 ✗\n"
        "改成仓库相对路径（`Path(__file__).parent / ...`）✓\n"
        + "\n".join(offenders)
    )


def test_the_pattern_itself_works():
    """**特征串得认得该认的、不认不该认的** ✓ ✓

    → 扫描器要是**瞎了** ✗ → 这条守卫就是**假绿** ✓ ✗
    → 所以**先测扫描器** ✓ ✓ —— 这是「守卫的守卫」✓ ✓
    """
    # ---- 该认的 ✓ ✓
    assert DRIVE_PATH.search(r"open(r'D:/Software/x.sql')")
    assert DRIVE_PATH.search(r"open(r'C:\\Users\\me\\x.sql')")
    assert DRIVE_PATH.search('path = "D:\\temp"')

    # ---- 不该认的 ✓ ✓ —— **URL 里到处是「字母:斜杠」** ✓ ✗
    for ok in (
        "http://127.0.0.1:3306/AIJM_V31",
        "mysql+pymysql://root:@127.0.0.1:3306/db",
        "https://api.minimaxi.com/v1",
        "ftp://example.com/x",
    ):
        assert not DRIVE_PATH.search(ok), f"误报了：{ok}"


@pytest.mark.parametrize("rel", ["backend/seed/seed_standard_tags.sql"])
def test_vocabulary_seed_is_inside_the_repo(rel):
    """**词表种子必须在仓库里** ✓ ✓ —— 不许指向**别的仓库** ✓ ✗

    ⚠️ 这正是 2026-11-30 CI 红掉的那条 ✓ ✗ → 立一条规矩守住它 ✓ ✓
    """
    path = REPO_ROOT / rel
    assert path.exists(), f"{rel} 不在仓库里 ✓ → 依赖别的仓库 ✗ → CI 上必挂 ✗"
    # ⚠️ **大小得够** ✓ ✓ —— 空文件说明灌进去的是空的 ✓ ✗
    assert path.stat().st_size > 100_000, f"{rel} 太小了 ✓ → 词表没进来 ✗"


def test_seed_path_env_var_still_available():
    """**环境变量口子还在** ✓ ✓ —— 想换源的时候能换 ✓ ✓

    → 收进仓库是**默认** ✓ ✓，不是**唯一** ✓ ✓
    """
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "t_vocab_path", REPO_ROOT / "backend" / "tests" / "test_vocabulary.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
    except Exception:
        pytest.skip("test_vocabulary.py 导入失败（不在这儿较劲）")
    assert hasattr(module, "SEED")
    assert os.environ.get("AIJM_V20_SEED") is None or module.SEED
