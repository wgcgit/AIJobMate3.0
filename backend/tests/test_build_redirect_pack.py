"""**挂靠改挂盲标派发包**（`exp/build_redirect_pack.py`）的守卫测试 ✓✓

## 守什么 ✓✓

1. **不许写死本机绝对路径** ✓✓
2. **盲标红线守卫是活的** ⇒ 造一个带「分数」的包 ⇒ 必须被拦下 ✓✓⚠️
3. **仓库里的派发包逐件过红线** ⇒ 无分数 / 无档位 / 无判定 / 无当前挂靠 ✓✓⚠️
4. **批次定义必须与人工初版判读表一致** ⇒
   ⇒ 第 1 批 = 人工判「错域」的词、第 2 批 = 人工判「需按域判」的词 ⇒
   ⇒ **哪天判读表改了、批次没跟上 ⇒ 这儿会红** ✓✓
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND / "exp"))

import build_redirect_pack as P  # noqa: E402
from anchor_word_census import REVIEW  # noqa: E402

PACK_DIR = BACKEND / "exp" / "label_tasks" / "redirect"


def test_no_hardcoded_absolute_paths() -> None:
    """**不许写死本机绝对路径** ✓✓"""
    hits = re.findall(r"[A-Za-z]:[\\/]", P.__file__ and Path(P.__file__).read_text(encoding="utf-8"))
    assert not hits, f"脚本里有绝对盘符：{hits}"


def test_blind_guard_blocks_forbidden_keys() -> None:
    """**盲标红线守卫是活的** ⇒ 带「分数」的包必须被拦下 ✓✓⚠️"""
    try:
        P.assert_blind({"组": [{"score": 3.2}]})
    except SystemExit as exc:
        assert "红线" in str(exc)
        return
    raise AssertionError("带分数的包竟然过了守卫 ⇒ 红线守卫失效了")


def test_committed_packs_are_blind() -> None:
    """**仓库里的派发包逐件过红线** ✓✓⚠️"""
    packs = sorted(PACK_DIR.glob("*.json"))
    assert packs, "派发包不在仓库里 ⇒ 派发物没落档"
    for p in packs:
        blob = p.read_text(encoding="utf-8")
        for key in P.FORBIDDEN_KEYS:
            assert f'"{key}"' not in blob, f"{p.name} 里有红线字段：{key}"


def test_batch_definition_matches_manual_reading() -> None:
    """**批次 = 人工初版判读表推导出来的** ⇒ 判读表改了 ⇒ 批次必须跟着改 ✓✓"""
    mis = {w for w, rec in REVIEW.items() if rec.get("判定") == "错域"}
    need = {w for w, rec in REVIEW.items() if rec.get("判定") == "需按域判"}
    assert set(P.BATCH_WORDS[1]) == mis, "第 1 批 ≠ 人工判「错域」的词"
    assert set(P.BATCH_WORDS[2]) == need, "第 2 批 ≠ 人工判「需按域判」的词"
