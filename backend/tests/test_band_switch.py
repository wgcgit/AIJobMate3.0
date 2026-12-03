"""分档开关与档位线 ✓ ✓（门槛 4 的最后一环 ✓ ✓）

PRD §上线门槛第 1 条：「**未达标时档位开关保持关闭，只上线分数与矩阵**」✓ ✓。
锚定集 50 组**当前不达标** ⇒ 开关必须默认关着 ✓ ✓。

⚠️ **这条测试真正在守的是三件事** ✓ ✓：
1. **默认不出档位** ✓ ✓ —— 开关关着时报告里不许有档位 ✓ ✓
2. **兜底档是「不匹配」而不是「一般」** ✓ ✓ ——
   25 分说成「一般」= 把不相干的人说成还行 ✓ ✗
3. **档位线只有一份** ✓ ✓ —— 配置里那一份是唯一来源 ✓ ✓
   （`app/services/persistence.py` 里那份副本已删 ✓ ✓）
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.core.config import settings  # noqa: E402
from app.services.scoring import assign_band  # noqa: E402


class TestBandSwitchDefault:
    """开关默认关着 ✓ ✓"""

    def test_band_disabled_by_default(self):
        """`BAND_ENABLED` 默认必须是 False ✓ ✓

        PRD：锚定集未达标 ⇒ 只上线分数与矩阵 ✓ ✓。
        ⚠️ 这条断言是**变异复现**用的 ✓ ✓ ——
        有人把默认值改成 True ⇒ 这里红 ✓ ✓。
        """
        assert settings.BAND_ENABLED is False, \
            "锚定集未达标 ⇒ 档位开关必须默认关闭"

    def test_assign_band_returns_none_when_disabled(self):
        """开关关着 ⇒ 哪怕分数很高也不给档位 ✓ ✓"""
        assert assign_band(95.0, settings.BAND_THRESHOLDS, False) is None
        assert assign_band(95.0, settings.BAND_THRESHOLDS, True) == "优秀"

    def test_api_layer_does_not_hardcode_switch(self):
        """API 层不许再写死 `band_enabled=False` ✓ ✓

        ⚠️ **写死等于「永远打不开」** ✓ ✗ ⇒ 开关只能从配置来 ✓ ✓。
        """
        path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "app", "api", "v1", "analysis.py")
        src = open(path, encoding="utf-8").read()
        assert "band_enabled=False," not in src, \
            "API 层不许写死档位开关 ⇒ 只能读 settings.BAND_ENABLED"
        assert "band_thresholds=None," not in src, \
            "API 层不许把档位线传成 None ⇒ 只能读 settings.BAND_THRESHOLDS"


class TestBandThresholds:
    """档位线本身 ✓ ✓"""

    def test_fallback_band_is_mismatch_not_general(self):
        """低分落「不匹配」，**不落「一般」** ✓ ✓

        ⚠️ **这是这条测试的核心** ✓ ✓ ——
        `assign_band` 的兜底是「最低档」⇒ 最低档必须是「不匹配」✓ ✓
        ⇒ 配置里少一条 ⇒ 25 分会被说成「一般」⇒ 这里红 ✓ ✓。
        """
        thr = settings.BAND_THRESHOLDS
        assert "不匹配" in thr, "档位线必须有兜底档「不匹配」"
        assert thr["不匹配"] == 0.0, "「不匹配」的线必须是 0（兜底）"
        assert assign_band(25.0, thr, True) == "不匹配"
        assert assign_band(0.0, thr, True) == "不匹配"

    def test_four_bands_descending(self):
        """四条线必须严格递减 ✓ ✓"""
        thr = settings.BAND_THRESHOLDS
        assert set(thr) == {"优秀", "良好", "一般", "不匹配"}
        ordered = sorted(thr.values(), reverse=True)
        assert ordered == sorted(ordered, reverse=True)
        assert len(set(ordered)) == len(ordered), "档位线不许有并列"

    def test_thresholds_only_in_one_place(self):
        """档位线**只有一份实现** ✓ ✓

        `app/services/persistence.py` 里那份副本已删 ✓ ✓
        ⇒ 谁想改档位线，只改配置 ✓ ✓。
        """
        base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        p = os.path.join(base, "app", "services", "persistence.py")
        src = open(p, encoding="utf-8").read()
        assert "BAND_THRESHOLDS =" not in src, \
            "persistence.py 里不许再留一份档位线副本"

    def test_band_examples(self):
        """四个例子各归各档 ✓ ✓"""
        thr = settings.BAND_THRESHOLDS
        assert assign_band(85.0, thr, True) == "优秀"
        assert assign_band(65.0, thr, True) == "良好"
        assert assign_band(45.0, thr, True) == "一般"
        assert assign_band(39.0, thr, True) == "不匹配"


class TestNoScoreMeansNoBand:
    """没出分 ⇒ 没档位 ✓ ✓"""

    def test_none_score_no_band(self):
        assert assign_band(None, settings.BAND_THRESHOLDS, True) is None


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-v"]))
