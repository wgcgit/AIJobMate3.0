"""方案乙样本量收益量化的守卫。

守住六件事：
1. 脚本里不许出现写死的绝对路径
2. 层人口钉死：留出集 A28/B17/C36；方案乙后 A28/B17/C81（只动 C 层）
3. 零事件 95% 上界必须是 rule of three（3/n），且层 C 从 8.3% 压到 3.7%
4. 半宽随 n 单调变小；缩小比例必须等于 1 - sqrt(n_before/n_after)
5. 已入库的产物必须自洽（与重算逐位一致）
6. 结论必须明说「更稳 ≠ 够准」，且不得把规划算术说成读数
"""

from __future__ import annotations

import io
import json
import os
import re
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
EXP = os.path.join(BACKEND, "exp")
sys.path.insert(0, EXP)

import holdout_sample_gain as hsg  # noqa: E402

ARTIFACT = os.path.join(EXP, "holdout", "sample_gain.json")


def _artifact():
    with io.open(ARTIFACT, encoding="utf-8") as fh:
        return json.load(fh)


def test_no_hardcoded_absolute_paths():
    src = io.open(os.path.join(EXP, "holdout_sample_gain.py"), encoding="utf-8").read()
    bad = re.findall(r"[A-Za-z]:[\\/][^\s\"']{3,}", src)
    assert not bad, bad
    assert not re.search(r"/tmp/", src)


def test_layer_population_is_pinned():
    art = _artifact()
    assert art["组数"]["各层前"] == {"A": 28, "B": 17, "C": 36}
    assert art["组数"]["各层后"] == {"A": 28, "B": 17, "C": 81}
    # 只允许动 C 层
    for layer in ("A", "B"):
        row = next(x for x in art["各层"] if x["层"] == layer)
        assert row["n_after"] == row["n_before"], layer


def test_rule_of_three_upper_bound():
    art = _artifact()
    c = next(x for x in art["各层"] if x["层"] == "C")
    assert c["零事件95%上界_before"] == pytest.approx(3.0 / 36)
    assert c["零事件95%上界_after"] == pytest.approx(3.0 / 81)
    assert c["零事件95%上界_before"] == pytest.approx(0.0833, abs=1e-4)
    assert c["零事件95%上界_after"] == pytest.approx(0.0370, abs=1e-4)


def test_halfwidth_shrinks_and_ratio_matches():
    art = _artifact()
    for row in art["各层"]:
        n_b, n_a = row["n_before"], row["n_after"]
        if n_a == n_b:
            continue
        expected = 1.0 - (n_b / n_a) ** 0.5
        assert row["半宽缩小比例"] == pytest.approx(expected, abs=1e-9)
        assert row["最坏情况半宽_after"] < row["最坏情况半宽_before"]


def test_committed_artifact_matches_recompute():
    from holdout_sample_gain import _load, build

    rebuilt = build(
        _load(hsg.DEFAULT_POPULATION),
        _load(hsg.DEFAULT_EXPAND),
    )
    assert rebuilt == _artifact()


def test_conclusion_says_stable_not_accurate():
    art = _artifact()
    concl = art["结论"]
    assert "更稳" in concl
    assert "够准" in concl
    # 规划算术不得被写成读数
    note = art["口径"]["注意"]
    assert "规划算术" in note
    assert "不得与任何读数混用" in note
    assert art["纪律"][0].startswith("只算不测")
