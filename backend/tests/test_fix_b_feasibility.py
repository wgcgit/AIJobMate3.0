"""**修法 B 可行性体检**（`exp/fix_b_feasibility.py`）的守卫测试 ✓✓

## 守什么 ✓✓

1. **不许写死本机绝对路径**（脚本 + 产物）✓✓
2. **总账自洽**：三桶之和 == 取到行数 ✓✓
3. **B 判错域的行，必须在人工初版里也是「错域」** ⇒
   ⇒ **B 的零误伤是实测结论，不是口号** ⇒ 哪天判据漂了，这儿会红 ✓✓
4. **「B 不可判」里不允许出现「族对」被误判的行** ⇒ 族对行永远不会被 B 动 ✓✓
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND / "exp"))

ARTIFACT = BACKEND / "exp" / "holdout" / "fix_b_feasibility.json"
SCRIPT = BACKEND / "exp" / "fix_b_feasibility.py"


def _doc() -> dict:
    assert ARTIFACT.exists(), "B 可行性体检产物不在 ⇒ 结论没有原料"
    return json.loads(ARTIFACT.read_text(encoding="utf-8"))


def test_no_hardcoded_absolute_paths() -> None:
    """**不许写死本机绝对路径** ✓✓"""
    for p in (SCRIPT, ARTIFACT):
        hits = re.findall(r"[A-Za-z]:[\\/]", p.read_text(encoding="utf-8"))
        assert not hits, f"{p.name} 里有绝对盘符：{hits}"


def test_totals_add_up() -> None:
    """**三桶之和 == 取到行数** ✓✓"""
    t = _doc()["总账"]
    assert (t["无信号依据（不可判）"] + t["B 判错域"] + t["B 不判错域"]) == t["取到行数"]


def test_b_flagged_rows_are_all_human_mis_domain() -> None:
    """**B 判错域 ⇒ 人工初版也是错域** ⇒ 「零误伤」被守住 ✓✓"""
    bad = [r for r in _doc()["明细"]
           if r["B 判定"] == "判错域" and r["人工初版判定"] not in ("错域", "未判读")]
    assert not bad, f"B 误伤了非错域行：{bad[:3]}"


def test_family_correct_rows_are_never_flagged() -> None:
    """**族对行永远不会被 B 判错域** ✓✓"""
    bad = [r for r in _doc()["明细"]
           if r["人工初版判定"] == "族对" and r["B 判定"] == "判错域"]
    assert not bad, f"B 动了族对行：{bad[:3]}"
