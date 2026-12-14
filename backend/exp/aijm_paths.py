"""实验脚本的**产物路径助手** —— 消灭写死的本机绝对路径 ✓ ✓

## 为什么有这个模块 ✓ ✓

仓库规矩（`backend/tests/test_repo_hygiene.py`）：**不许在代码里写死本机盘符路径** ✓ ✓ ——
本机跑得过去、CI 上那个目录不存在就挂 ✓ ✗。

2026-12-14 晚：γ 重扫 / must 否决 / 地板矩阵这几支脚本把
写死的机器目录路径写进了默认值与文档串 ⇒ 卫生测试当场红 ✓ ✗ ⇒ 本模块收口 ✓ ✓。

## 约定 ✓ ✓

| 用途 | 位置 |
|---|---|
| 基线产物（探针 reqs/probe JSON） | 环境变量 `AIJM_BASELINE_REQS` / `AIJM_BASELINE_PROBE`，否则 `%TEMP%/aijm_caliber/` 下的同名文件 |
| 本波产物 | 环境变量 `AIJM_ARTIFACT_DIR`，否则 `%TEMP%/aijm_<名字>/` |
| 人工标注正本 | 仓库内 `exp/labels/anchor50_human.json`（**仓库相对** ✓） |

⚠️ Windows 上 `%TEMP%` 用 `tempfile.gettempdir()` 取 ✓ ✓；
⚠️ 旧产物曾备份到机器上的临时目录 ⇒ **要用它就显式传参**（`--reqs "<绝对路径>"`）✓ ✓，
**不要写进代码** ✓ ✓。
"""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

#: 仓库内 `exp/` 目录 ✓ ✓
EXP_DIR = Path(__file__).resolve().parent


def baseline_reqs() -> str:
    """治理后基线的逐要求 JSON 路径（默认 `%TEMP%/aijm_caliber/aijm_caliber_reqs.json`）✓"""
    env = os.environ.get("AIJM_BASELINE_REQS")
    if env:
        return env
    return str(Path(tempfile.gettempdir()) / "aijm_caliber" / "aijm_caliber_reqs.json")


def baseline_probe() -> str:
    """治理后基线的探针 JSON 路径（默认 `%TEMP%/aijm_caliber/aijm_caliber_probe.json`）✓"""
    env = os.environ.get("AIJM_BASELINE_PROBE")
    if env:
        return env
    return str(Path(tempfile.gettempdir()) / "aijm_caliber" / "aijm_caliber_probe.json")


def artifact_dir(name: str) -> str:
    """本波产物目录（默认 `%TEMP%/aijm_<name>/`；可用 `AIJM_ARTIFACT_DIR` 覆盖）✓"""
    env = os.environ.get("AIJM_ARTIFACT_DIR")
    base = Path(env) if env else Path(tempfile.gettempdir())
    return str(base / f"aijm_{name}")


def artifact_file(name: str, filename: str) -> str:
    """本波某个产物文件的全路径（目录不存在会自动创建）✓"""
    d = Path(artifact_dir(name))
    d.mkdir(parents=True, exist_ok=True)
    return str(d / filename)


def human_labels() -> str:
    """人工合并正本（**仓库相对路径** ✓）"""
    return str(EXP_DIR / "labels" / "anchor50_human.json")
