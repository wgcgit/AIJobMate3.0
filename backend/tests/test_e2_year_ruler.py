"""**E-2 形态级模拟**（`exp/e2_year_ruler.py`）的守卫 ✓✓

## 守什么 ✓✓

1. **不许写死本机绝对路径** ✓✓
2. **必须复用现成尺子**（`ab_binding_compare.FINAL_SPEC` / `THR` / `COVERAGE_FLOOR`）⇒
   ⇒ **不许自己重写一套分数口径** ✓✓
3. **对账**：留出集基线臂与冻结件**逐位相同** ⇒ 差异组数必须为 0 ✓✓
4. **把三条读数钉住**（免得以后有人改口径时没人发现结论变了）✓✓⚠️
   * 形态 A 在留出集**净负向**（一致率降、假升升）⚠️
   * 形态 B 在留出集**正向**（一致率升、假杀降）
   * 形态 C 在留出集**改动 0 行** ⇒ 「留出集的假升不是年限造成的」这条证据不许悄悄消失 ✓✓
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND / "exp"))

import ab_binding_compare as ABC  # noqa: E402
import e2_year_ruler as R  # noqa: E402

ARTIFACT = BACKEND / "exp" / "holdout" / "e2_year_ruler.json"


def _doc() -> dict:
    assert ARTIFACT.exists(), "E-2 形态读数产物不在 ⇒ 结论没有原料"
    return json.loads(ARTIFACT.read_text(encoding="utf-8"))


def _set(name: str) -> dict:
    for s in _doc()["各样本集"]:
        if s["样本集"] == name:
            return s
    raise AssertionError(f"产物里没有样本集 {name}")


def test_no_hardcoded_absolute_paths() -> None:
    """**不许写死本机绝对路径** ✓✓"""
    hits = re.findall(r"[A-Za-z]:[\\/]", Path(R.__file__).read_text(encoding="utf-8"))
    assert not hits, f"脚本里有绝对盘符：{hits}"


def test_reuses_the_existing_ruler() -> None:
    """**必须复用现成尺子** ⇒ 不许自己重写一套分数口径 ✓✓"""
    assert R.ABC.FINAL_SPEC is ABC.FINAL_SPEC
    assert R.ABC.THR is ABC.THR
    assert R.ABC.COVERAGE_FLOOR == ABC.COVERAGE_FLOOR


def test_baseline_reconciles_with_the_frozen_file() -> None:
    """**对账**：基线臂与冻结件逐位相同 ✓✓"""
    rec = _set("留出集81")["对账"]
    assert rec is not None, "留出集没有对账记录 ⇒ 口径可能不是同一格"
    assert rec["差异组数"] == 0, f"基线与冻结件不一致：{rec['差异样例']}"


def test_shape_a_is_net_negative_on_holdout() -> None:
    """**形态 A（定死口径）在留出集净负向** ⇒ 钉住这条读数 ⚠️"""
    base = _set("留出集81")["基线"]["全体"]
    a = _set("留出集81")["E-2 各分数口径"]["固定5"]["指标"]["全体"]
    assert a["一致率"] < base["一致率"], "形态 A 不再是负向 ⇒ 结论变了 ⇒ 必须重写报告与签字页"
    assert a["假升"] > base["假升"], "形态 A 的假升没再增加 ⇒ 同上"


def test_shape_b_is_positive_on_holdout_but_negative_on_dw40() -> None:
    """**形态 B 两把尺子方向相反** ⇒ 这就是「不能拍」的根据 ⇒ 钉住 ✓✓⚠️"""
    h_base = _set("留出集81")["基线"]["全体"]
    h_b = _set("留出集81")["E-2 各分数口径"]["B-门槛层判读"]["指标"]["全体"]
    assert h_b["一致率"] > h_base["一致率"], "留出集侧不再是正向 ⇒ 结论变了"
    d_base = _set("DW40")["基线"]["全体"]
    d_b = _set("DW40")["E-2 各分数口径"]["B-门槛层判读"]["指标"]["全体"]
    assert d_b["一致率"] < d_base["一致率"], "DW40 侧不再是负向 ⇒ 两把尺子不再相反 ⇒ 可以拍形态了"


def test_shape_c_touches_nothing_on_holdout() -> None:
    """**形态 C 在留出集改动 0 行** ⇒ 「假升不是年限造成的」这条证据 ✓✓"""
    c = _set("留出集81")["E-2 各分数口径"]["C-只挡不救"]
    assert not c["改动的行"], "形态 C 在留出集开始有改动了 ⇒ 「假升不是年限造成的」不再成立 ⇒ 必须重写报告"
