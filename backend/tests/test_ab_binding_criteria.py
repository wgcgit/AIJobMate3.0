"""抽证绑定 `x1` · **七条预登记口径裁决脚本**的守卫测试 ✓✓

## 守什么 ✓✓

1. **七条口径的 id 与顺序写死** ⇒ 不许事后增删/改序 ✓✓
2. **档位线逐位等于冻结件**（`exp/holdout/holdout81_product_scores_final.json`）
   ⇒ 裁决脚本不许用别的线算档 ✓✓
3. **档位线与登记生产线（`app/core/band_lines.py`）差 < 1e-3**
   ⇒ 生产线的四舍五入不许悄悄改口径 ✓✓
4. **护栏 / 层边界行为**（0.40 护栏、0.60 分层）⇒ 别改这两条 ✓✓
5. **矩阵口径与对外口径是两套**（矩阵不带护栏）⇒ 别混用 ✓✓

## 为什么要有 ✓✓

「看数之前写死的七条口径」是本项目的纪律 ⇒ **口径本身要被机器守着**，
不然下一次实跑就有人「顺手把第 ② 条改成固定 population 口径」⇒ 那就等于事后改口径 ✓✗
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND / "exp"))

import ab_binding_criteria as C  # noqa: E402

FREEZE = BACKEND / "exp" / "holdout" / "holdout81_product_scores_final.json"


def test_seven_criteria_ids_and_order_are_fixed() -> None:
    """**七条口径的 id 与顺序写死** ✓✓"""
    src = (BACKEND / "exp" / "ab_binding_criteria.py").read_text(encoding="utf-8")
    ids = re.findall(r'_mk\("(\d)"', src)
    assert ids == ["1", "2", "3", "4", "5", "6", "7"], f"七条口径的 id/顺序变了：{ids}"


def test_band_lines_equal_frozen_file() -> None:
    """**档位线逐位等于冻结件** ✓✓"""
    assert FREEZE.exists(), "冻结件不在 ⇒ 裁决脚本没有权威线可比"
    data = json.loads(FREEZE.read_text(encoding="utf-8"))
    frozen = data["定稿格"]["档位线"]
    assert frozen == C.THR, f"裁决线的档位线与冻结件不一致：{frozen} vs {C.THR}"


def test_band_lines_close_to_registered_production_line() -> None:
    """**与登记生产线（band_lines.py）差 < 1e-3** ✓✓"""
    sys.path.insert(0, str(BACKEND))
    from app.core.band_lines import PAIRED_BAND_LINES

    reg = PAIRED_BAND_LINES["coverage_product"]
    for band in ("优秀", "良好", "一般", "不匹配"):
        assert abs(reg[band] - C.THR[band]) < 1e-3, (
            f"{band} 登记线 {reg[band]} 与裁决线 {C.THR[band]} 差 ≥1e-3 ⇒ 口径漂了")


def test_coverage_floor_and_layer_boundaries() -> None:
    """**护栏 0.40 / 分层 0.60 的边界行为** ✓✓"""
    assert C.COVERAGE_FLOOR == 0.40
    # 护栏：0.40 整 ⇒ 出分；0.3999 ⇒ 不匹配
    assert C.band_of(50.0, 0.40) == "优秀"
    assert C.band_of(50.0, 0.3999) == "不匹配"
    # 无分 ⇒ 不匹配
    assert C.band_of(None, 0.9) == "不匹配"
    # 分层：A ≥0.60 / B ≥0.40 / C <0.40
    assert C.layer_of(0.60) == "A"
    assert C.layer_of(0.5999) == "B"
    assert C.layer_of(0.40) == "B"
    assert C.layer_of(0.3999) == "C"


def test_matrix_caliber_has_no_floor() -> None:
    """**矩阵口径不带护栏**（对外口径带）⇒ 两套不可混用 ✓✓"""
    # 覆盖度低但分数高 ⇒ 矩阵口径仍给档，对外口径判不匹配
    assert C.matrix_band_of(50.0) == "优秀"
    assert C.band_of(50.0, 0.1) == "不匹配"
    # 同一份线在两种口径下都要能算
    thr = {"优秀": 35.8182, "良好": 26.5206, "一般": 9.0297, "不匹配": 0.0}
    assert C.matrix_band_of(30.0, thr) == "良好"


def test_no_hardcoded_absolute_paths() -> None:
    """**不许写死本机绝对路径** ✓✓"""
    src = (BACKEND / "exp" / "ab_binding_criteria.py").read_text(encoding="utf-8")
    hits = re.findall(r"[A-Za-z]:[\\/]", src)
    assert not hits, f"脚本里有绝对盘符：{hits}"


def test_arm_label_and_binding_flag_are_recorded() -> None:
    """**产物必须自报是哪条臂 + 哪面旗** ✓✓

    ⚠️ 历史产物把「开臂」那个键**一律写死成「x1」** ⇒
    `..._x2.json` / `..._x3.json` 光看文件分不出是哪条臂（且 x2/x3 汇总数字完全一样）
    ⇒ ⇒ 这条守卫防止同类缺口再犯 ✓✓
    """
    src = (BACKEND / "exp" / "ab_binding_criteria.py").read_text(encoding="utf-8")
    assert '--arm-label' in src, "脚本没有 --arm-label ⇒ 产物无法自报是哪条臂"
    assert '--binding-flag' in src, "脚本没有 --binding-flag ⇒ 产物无法自报是哪面旗"
    assert '开臂标签' in src and '开臂绑定旗' in src, "口径块没有记溯源字段"
    # 臂键不得再写死
    assert '("基线", off), ("x1", on)' not in src, "臂键又写死成 x1 了 ⇒ 换个臂就会串"


def test_manifest_covers_all_six_artifacts() -> None:
    """**溯源旁注必须盖住六件产物** ✓✓ —— 少一件就还有一件会被人误读"""
    manifest_path = BACKEND / "exp" / "holdout" / "ab_binding_criteria_manifest.json"
    assert manifest_path.exists(), "溯源旁注不在 ⇒ 六件产物分不出臂"
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    listed = {e["文件"] for e in data["文件"]}
    expected = {
        "exp/holdout/ab_binding_criteria.json",
        "exp/holdout/ab_binding_criteria_x2.json",
        "exp/holdout/ab_binding_criteria_x3.json",
        "exp/holdout/ab_binding_criteria_dw40_x1.json",
        "exp/holdout/ab_binding_criteria_dw40_x2.json",
        "exp/holdout/ab_binding_criteria_dw40_x3.json",
    }
    assert listed == expected, f"旁注盖不全：缺 {expected - listed} · 多 {listed - expected}"
    for e in data["文件"]:
        assert e["臂标签"] in ("x1", "x2", "x3"), f"臂标签不对：{e}"
        assert e["绑定旗"].endswith(e["臂标签"]), f"旗与臂不匹配：{e}"
        assert (BACKEND / e["文件"]).exists(), f"旁注指向的文件不在：{e['文件']}"


def test_manifest_has_no_absolute_paths() -> None:
    """**旁注里不许写死本机绝对路径** ✓✓"""
    manifest_path = BACKEND / "exp" / "holdout" / "ab_binding_criteria_manifest.json"
    text = manifest_path.read_text(encoding="utf-8")
    hits = re.findall(r"[A-Za-z]:[\\/]", text)
    assert not hits, f"旁注里有绝对盘符：{hits}"
