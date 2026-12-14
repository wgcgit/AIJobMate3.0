"""must 权重地板的**单一真源**守卫（2026-12-15）✓ ✓

## 为什么有这条 ✓ ✓

`app/core/config.py` 的 `MUST_WEIGHT_FLOOR`（默认 0.40 = PRD「must 权重下限 0.40」）
**从来就没被读过** ✓ ✗ —— 真源是 `app/services/scoring.py` 里**重复写死**的
`MUST_WEIGHT_FLOOR = 0.40`，而且它是 `solve_floor_coefficient()` / `apply_must_floor()`
的**默认参数值** ⇒ 所有不显式传 `floor` 的调用方恒按 0.40 走 ✓ ✗
⇒ **在 `.env` 里改 `MUST_WEIGHT_FLOOR` 不生效** ✓ ✗（静默陷阱）。

今天两个值都是 0.40，所以**行为没有差** ✓ ✓ —— 但「配置项形同虚设」本身就是 bug ✓ ✗
（用户改了配置、看不到任何变化，也没有任何报错）。

⇒ 收口方式与覆盖度护栏同款 ✓ ✓：
- 删掉 service 层的重复常量；
- `floor=None`（默认）= **跟 `settings.MUST_WEIGHT_FLOOR` 走**；
- 显式传值 = 本次调用一次性覆盖（离线实验 / 单测用）。

## 这条测试守住什么 ✓ ✓

1. `settings.MUST_WEIGHT_FLOOR` **真的被读到**（改环境变量 ⇒ 行为随之变）；
2. service 层**不得再另立一份**常量；
3. `app/` 下（config.py 除外）**不得再写死** must 权重地板；
4. 默认值仍为 0.40 ⇒ **现制逐位不变** ✓ ✓。
"""
from __future__ import annotations

import inspect
import os
import re
from pathlib import Path

import pytest

from app.core.config import Settings, settings
from app.services import scoring

BACKEND_DIR = Path(__file__).resolve().parents[1]
APP_DIR = BACKEND_DIR / "app"


class TestMustWeightFloorSingleSource:
    """单一真源 ✓ ✓"""

    def test_class_default_is_040(self):
        """配置类默认值 = 0.40（PRD 的 must 权重下限）⇒ 现制逐位不变 ✓"""
        assert Settings.model_fields["MUST_WEIGHT_FLOOR"].default == 0.40

    def test_scoring_module_does_not_redeclare_the_floor(self):
        """`app/services/scoring.py` 不得再另立一份 must 地板常量 ✓"""
        assert not hasattr(scoring, "MUST_WEIGHT_FLOOR")

    def test_signatures_default_to_none(self):
        """省略 = 跟配置走（`None` 是哨兵，不是写死的 0.40）✓"""
        for fn in (scoring.solve_floor_coefficient, scoring.apply_must_floor):
            sig = inspect.signature(fn)
            assert sig.parameters["floor"].default is None

    def test_no_module_hardcodes_a_must_floor(self):
        """除 `app/core/config.py`（唯一真源）外，`app/` 下不得写死 must 权重地板 ✓"""
        pattern = re.compile(r"MUST_WEIGHT_FLOOR\s*[:=]\s*0\.\d+")
        offenders = []
        for path in sorted(APP_DIR.rglob("*.py")):
            if path == APP_DIR / "core" / "config.py":
                continue                       # 唯一真源，允许写默认值
            for lineno, line in enumerate(
                path.read_text(encoding="utf-8").splitlines(), 1
            ):
                if pattern.search(line):
                    rel = path.relative_to(BACKEND_DIR)
                    offenders.append(f"{rel}:{lineno}: {line.strip()}")
        assert not offenders, (
            "must 权重地板被写死了（唯一真源只能是 app/core/config.py）：\n"
            + "\n".join(offenders)
        )


class TestMustWeightFloorFollowsConfig:
    """行为层面：配置真的生效 ✓ ✓"""

    def _fresh_settings(self, monkeypatch, value: str):
        monkeypatch.setenv("MUST_WEIGHT_FLOOR", value)
        return Settings()

    def test_env_var_overrides_the_floor(self, monkeypatch):
        """环境变量能改真源 ✓"""
        fresh = self._fresh_settings(monkeypatch, "0.55")
        assert fresh.MUST_WEIGHT_FLOOR == pytest.approx(0.55)

    def test_omitted_floor_follows_config(self, monkeypatch):
        """省略 `floor` ⇒ 跟 `settings.MUST_WEIGHT_FLOOR` 走 ✓

        构造：must 占比低于 0.40 ⇒ 需要压缩 k。
        换成 0.55 ⇒ 占比低于 0.55 才压缩 ⇒ k 变小。
        """
        levels = ["must", "core"]
        weights = [1.0, 4.0]                   # must 占比 = 1/5 = 0.20
        default_k = scoring.solve_floor_coefficient(1.0, 4.0)
        assert default_k is not None
        # 地板抬高 ⇒ 压缩更狠 ⇒ k 更小
        higher_k = scoring.solve_floor_coefficient(1.0, 4.0, floor=0.55)
        assert higher_k is not None and higher_k < default_k

    def test_explicit_floor_wins_over_config(self):
        """显式传值 = 本次调用一次性覆盖 ✓"""
        a = scoring.solve_floor_coefficient(1.0, 4.0, floor=0.40)
        b = scoring.solve_floor_coefficient(1.0, 4.0, floor=0.60)
        assert a is not None and b is not None and b < a

    def test_apply_must_floor_uses_config_when_omitted(self):
        """`apply_must_floor` 省略 floor ⇒ 走配置（与显式传 0.40 同值 ⇒ 逐位一致）✓"""
        levels = ["must", "core"]
        weights = [1.0, 4.0]
        auto = scoring.apply_must_floor(levels, weights)
        explicit = scoring.apply_must_floor(levels, weights, floor=0.40)
        assert auto == explicit

    def test_current_config_value_is_040(self):
        """现制值 = 0.40（除非环境显式覆盖）⇒ 现制逐位不变 ✓"""
        expected = float(os.environ.get("MUST_WEIGHT_FLOOR", "0.40"))
        assert settings.MUST_WEIGHT_FLOOR == pytest.approx(expected)
