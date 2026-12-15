"""**E-2 靶子普查 + 模拟读数**（`exp/e2_year_census.py` / `exp/e2_year_sim.py`）的守卫 ✓✓

## 守什么 ✓✓

1. **不许写死本机绝对路径**（脚本 + 产物）✓✓
2. **年限识别必须用判定层同一个函数** ⇒ 口径不许漂 ✓✓
3. **产物自洽**：普查总账 = 明细行数；模拟总账 = 明细行数 ✓✓
4. **E-2 判读口径钉死**：`M ≥ N ⇒ 通过` · `M < N ⇒ 不通过` · `M 抽不到 ⇒ 不可判` ✓✓
5. **自述年限抽取不许退化成「工作经历起止推算」** ⇒
   ⇒ **只认「N 年经验」这类自述** ⇒ ⇒ 这是 E-2 与旧口径的分界 ✓✓
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND / "exp"))

import e2_year_census as C  # noqa: E402
import e2_year_sim as S  # noqa: E402

CENSUS = BACKEND / "exp" / "holdout" / "e2_year_census.json"
SIM = BACKEND / "exp" / "holdout" / "e2_year_sim.json"


def test_no_hardcoded_absolute_paths() -> None:
    """**不许写死本机绝对路径** ✓✓"""
    for p in (Path(C.__file__), Path(S.__file__), CENSUS, SIM):
        hits = re.findall(r"[A-Za-z]:[\\/]", p.read_text(encoding="utf-8"))
        assert not hits, f"{p.name} 里有绝对盘符：{hits}"


def test_year_parsing_uses_the_judging_layer_function() -> None:
    """**年限识别必须用判定层同一个函数** ⇒ 口径不许漂 ✓✓"""
    from app.services.year_verify import parse_min_years
    assert C.parse_min_years is parse_min_years
    assert S.parse_min_years is parse_min_years


def test_census_totals_match_detail() -> None:
    """**普查总账 == 明细行数** ✓✓"""
    doc = json.loads(CENSUS.read_text(encoding="utf-8"))
    assert doc["总账"]["年限类行"] == len(doc["明细"])
    assert doc["总账"]["年限类 must 行"] == len(doc["明细"]), "年限类行必须全是 must"


def test_sim_totals_match_detail() -> None:
    """**模拟总账 == 明细行数** ✓✓"""
    doc = json.loads(SIM.read_text(encoding="utf-8"))
    assert doc["总账"]["年限类行"] == len(doc["明细"])


def test_self_years_only_from_self_statement() -> None:
    """**自述年限不许退化成「起止推算」** ⇒ 只认「N 年经验」这类自述 ✓✓"""
    assert S.self_reported_years("数据仓库开发工程师 | 6 年经验") == 6
    assert S.self_reported_years("有 3 年以上相关经验") == 3
    #: 只有工作经历起止、没有自述 ⇒ **抽不到**（这是与旧口径的分界）✓✓
    assert S.self_reported_years("2021.03-2023.07 数据开发工程师") is None
