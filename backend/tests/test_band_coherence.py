"""档位线 ⇄ γ 变体的**配对守卫**（2026-12-15）✓ ✓

## 为什么要有这条 ✓ ✓

覆盖合成 `S = S_raw × (γ + (1−γ)·C)` 里 γ 改的是**分数分母** ✓ ✗
⇒ γ 一变，所有组的分数整体缩放 ⇒ **档位线必须跟着换** ✓ ✓
⇒ 「γ 换了线没换」= **半开** ⇒ 后果不是报错，而是**静默把用户分错档** ✓ ✗
（γ=0 配 80/60/40 ⇒ 几乎全落「不匹配」；γ=1 配 35.82/26.52/9.03 ⇒ 几乎全落「优秀」）✓ ✗

⇒ 守卫在**启动时**响亮拦住（`app/core/config.py::validate_runtime_settings`）✓ ✓

## 这条测试守住什么 ✓ ✓

1. 开关**关着** ⇒ 不校验（现制默认路径不受影响）✓；
   （2026-12-15 签字后默认 γ = `coverage_blend_010`、护栏 0.40、判定层四件；
   **档位开关仍关** ⇒ γ=0.1 的线未重冻前，守卫不拦、也不许开 ✓ ✓）；
2. 开关**开着** ⇒ 线必须与该 γ **逐位相等** ✓；
3. **没登记配对线的 γ** ⇒ 开关不许开 ✓；
4. 阈值必须**四档齐全且严格单调** ✓；
5. **每个 γ 预设都必须有明确处置**（登记了线，或登记进「不许开」集合）——
   ⇒ 将来新增 γ 预设时，**不能悄悄漏掉配对线** ✓ ✓。
"""
from __future__ import annotations

import pytest

from app.core.band_lines import (
    NO_PAIRED_LINE,
    PAIRED_BAND_LINES,
    check_band_coherence,
)
from app.core.config import Settings, settings
from app.services.scoring import SCALE_RECAL_PRESETS

现制线 = {"优秀": 80.0, "良好": 60.0, "一般": 40.0, "不匹配": 0.0}
# γ=0 的线 = 判定层六件实测（2026-12-15）⇒ 与 `band_lines.PAIRED_BAND_LINES` 逐位相同
γ0线 = {"优秀": 35.8182, "良好": 26.5206, "一般": 9.0297, "不匹配": 0.0}


class Test默认路径不受影响:
    def test_默认档位开关关着(self):
        """档位开关默认关 ⇒ 守卫不拦 ✓

        2026-12-15 签字：默认 γ = `coverage_product`（γ=0）⇒ 它的线**已登记**✓ ✓
        ⇒ 开关**可以**开，但还要过留出复核与分布复核 ⇒ 现在**保持关** ✓ ✓
        """
        assert settings.BAND_ENABLED is False
        assert settings.SCALE_RECAL_VARIANT == "coverage_product"

    def test_开关关着时任意线都放行(self):
        """开关关着 ⇒ 线不生效 ⇒ 不校验 ✓"""
        check_band_coherence(False, None, 现制线)
        check_band_coherence(False, "coverage_product", {"优秀": 1.0})  # 垃圾值也放行
        check_band_coherence(False, "coverage_blend_010", {})

    def test_默认线仍是80_60_40但开关关着不生效(self):
        """线还是现制的 80/60/40 —— 但 γ 已切 0 ⇒ 线**不生效**（开关关着）✓ ✓

        ⚠️ 这正是「γ 与线成对」的现状：**开关打开前**必须把 `BAND_THRESHOLDS`
        换成登记在案的 γ=0 线（35.8182 / 26.5206 / 9.0297），否则守卫响亮拦住 ✓ ✓
        """
        assert settings.BAND_THRESHOLDS == 现制线
        assert settings.BAND_ENABLED is False


class Test成对才放行:
    def test_γ1配现制线放行(self):
        check_band_coherence(True, None, 现制线)

    def test_γ0配γ0线放行(self):
        check_band_coherence(True, "coverage_product", γ0线)

    def test_γ0配现制线必须报错(self):
        """半开：γ=0 却用 80/60/40 ⇒ 拒绝 ✓"""
        with pytest.raises(ValueError) as e:
            check_band_coherence(True, "coverage_product", 现制线)
        assert "不成对" in str(e.value)

    def test_现制配γ0线必须报错(self):
        """半开：γ=1 却用 35.82/26.52/9.03 ⇒ 拒绝 ✓"""
        with pytest.raises(ValueError) as e:
            check_band_coherence(True, None, γ0线)
        assert "不成对" in str(e.value)

    def test_只差一点点也要报错(self):
        """线差 0.01 也是半开（别拿"四舍五入"当理由）✓"""
        bad = dict(γ0线)
        bad["一般"] = 9.04
        with pytest.raises(ValueError):
            check_band_coherence(True, "coverage_product", bad)


class Test没有配对线的γ不许开档位:
    @pytest.mark.parametrize("variant", sorted(NO_PAIRED_LINE))
    def test_未登记的变体不许开(self, variant):
        with pytest.raises(ValueError) as e:
            check_band_coherence(True, variant, 现制线)
        assert "尚无配对档位线" in str(e.value)

    def test_未知的变体名也不许开(self):
        """完全没登记的名字 ⇒ 不许开（不静默）✓"""
        with pytest.raises(ValueError):
            check_band_coherence(True, "coverage_nonexistent", 现制线)


class Test阈值本身要合法:
    def test_缺档位要报错(self):
        with pytest.raises(ValueError) as e:
            check_band_coherence(True, None, {"优秀": 80.0, "良好": 60.0, "一般": 40.0})
        assert "缺档位" in str(e.value)

    def test_非严格单调要报错(self):
        with pytest.raises(ValueError) as e:
            check_band_coherence(True, None, {"优秀": 60.0, "良好": 60.0, "一般": 40.0, "不匹配": 0.0})
        assert "严格单调" in str(e.value)

    def test_倒序要报错(self):
        with pytest.raises(ValueError):
            check_band_coherence(True, None, {"优秀": 40.0, "良好": 60.0, "一般": 80.0, "不匹配": 0.0})


class Test每个γ预设都有明确处置:
    def test_所有预设都被覆盖(self):
        """新增 γ 预设时**不能悄悄漏掉配对线** ✓ ✓

        每个 `SCALE_RECAL_PRESETS` 的名字必须二选一：
        登记了 `PAIRED_BAND_LINES`，或登记进 `NO_PAIRED_LINE` ✓ ✓。
        """
        for name in SCALE_RECAL_PRESETS:
            covered = (name in PAIRED_BAND_LINES) or (name in NO_PAIRED_LINE)
            assert covered, (
                f"γ 预设 {name!r} 没有明确处置：要么在 PAIRED_BAND_LINES 登记配对线，"
                f"要么在 NO_PAIRED_LINE 登记「档位不许开」。"
            )

    def test_登记表里没有未知预设(self):
        """反过来：登记表里不能出现不存在的 γ 预设（防手滑）✓"""
        for name in PAIRED_BAND_LINES:
            if name is None:
                continue
            assert name in SCALE_RECAL_PRESETS, f"{name!r} 不是已知的 γ 预设"

    def test_两份登记不重叠(self):
        assert not (set(PAIRED_BAND_LINES) - {None}) & set(NO_PAIRED_LINE)

    def test_每条登记线本身严格单调(self):
        for name, lines in PAIRED_BAND_LINES.items():
            vals = [lines[k] for k in ("优秀", "良好", "一般", "不匹配")]
            assert all(a > b for a, b in zip(vals, vals[1:])), f"{name!r} 的线不单调"


class Test启动即拦:
    def test_半开配置会在启动校验里报错(self, monkeypatch):
        """`validate_runtime_settings` 走同一条守卫 ⇒ 半开起不来 ✓"""
        from app.core import config as config_mod

        monkeypatch.setattr(config_mod.settings, "BAND_ENABLED", True, raising=False)
        monkeypatch.setattr(config_mod.settings, "SCALE_RECAL_VARIANT", "coverage_product", raising=False)
        with pytest.raises(ValueError):
            config_mod.validate_runtime_settings()

    def test_现制配置启动校验通过(self, monkeypatch):
        """现制配置（γ 与线**配对**）过得了启动校验 ✓ ✓

        ⚠️ **必填环境变量得先补上** ✓✓ —— `validate_runtime_settings` 除了档位线那段，
        还要查 `JWT_SECRET_KEY` / `OPENAI_API_KEY` ⇒ **CI 上没有 `.env`**（也不该有）✓ ✗
        ⇒ 不补就抛 `RuntimeError` ⇒ 那条报错是**环境问题、不是档位线问题** ✓ ✓
        ⇒ 所以这条用例**只该管档位线这一段** ⇒ 先把两个必填项补成占位值再跑 ✓ ✓
        （⚠️ 本机有 `.env` 时这几个字段本来就有值 ⇒ 补成占位值也不影响任何断言 ✓✓）
        """
        from app.core import config as config_mod

        monkeypatch.setattr(config_mod.settings, "JWT_SECRET_KEY", "test-only", raising=False)
        monkeypatch.setattr(config_mod.settings, "OPENAI_API_KEY", "test-only", raising=False)
        config_mod.validate_runtime_settings()

    def test_配置类默认值不变(self):
        assert Settings.model_fields["BAND_ENABLED"].default is False
        assert Settings.model_fields["BAND_THRESHOLDS"].default == 现制线
        # 2026-12-15 签字：γ 默认 coverage_product（γ=0）✓ ✓
        assert Settings.model_fields["SCALE_RECAL_VARIANT"].default == "coverage_product"
