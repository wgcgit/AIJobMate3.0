"""覆盖度护栏参数化（立项卡 E，2026-12-14）的用例 —— 钉住四件事 ✓✓

1. **默认 0.40**（PRD §聚合与护栏第 2 条；2026-12-15 签字 0.60 → 0.40，
   选项丙）—— 翻默认属**主理人签字范围**（已签；立项卡 E §3.1 取乙版）；
2. **可配置**：环境变量 / `.env` 能覆盖（pydantic-settings）⇒ **回滚 = 改回一个数**；
3. **护栏只有一个真源**：`app/services/scoring.py` 不再另立一份常量，
   `aggregate()` 省略阈值时跟 `settings.COVERAGE_FLOOR` 走（不再写死 0.60），
   `app/` 下不得再有写死的护栏阈值；
4. **护栏与 γ 旗解耦**：护栏是**独立**的一维，改护栏不动 `SCALE_RECAL_VARIANT`
   （立项卡 E §3.2 / 卡 F §0.1「必须与 γ 变更同窗验收」）——
   ⚠️ **「解耦」≠「不许同时开」**：2026-12-15 签字的那一组（护栏 0.40 + γ=0 + 六件）
   正是**同窗验收过**的组合 ✓ ✓（改动时仍须同窗重验）。

零 chat 调用、零 DB 依赖（纯计算 + 配置）。
"""

import inspect
import os
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.core.config import Settings, settings  # noqa: E402
from app.services import scoring  # noqa: E402
from app.services.scoring import (  # noqa: E402
    JudgementResult,
    aggregate,
    assign_band,
)

BACKEND_DIR = Path(__file__).resolve().parents[1]
APP_DIR = BACKEND_DIR / "app"

BAND_THRESHOLDS = {"优秀": 80.0, "良好": 60.0, "一般": 40.0, "不匹配": 0.0}


# ---------------------------------------------------------------- 夹具


def _half_covered_rows():
    """一组覆盖度 ≈ 0.50 的判定结果（判定项权重 0.50 / 未证明 0.50）。

    R1 must 满足 s=5（w=0.30）、R2 core 满足 s=4（w=0.20）、R3 plus 未证明（w=0.50）
    ⇒ C = 0.50/1.00 = 0.50 ⇒ 在 0.40 护栏**之上**、0.60 护栏**之下**
    ⇒ 现行默认（0.40）**出分**，回滚值（0.60）**不出分** ⇒ 一组同时钉住两条路径 ✓ ✓
    """
    rows = [
        JudgementResult(req_code="R1", level="must", weight=0.30,
                        state="满足", score=5),
        JudgementResult(req_code="R2", level="core", weight=0.20,
                        state="满足", score=4),
        JudgementResult(req_code="R3", level="plus", weight=0.50,
                        state="简历未证明", score=None),
    ]
    weights = [0.30, 0.20, 0.50]
    levels = ["must", "core", "plus"]
    return rows, weights, levels


# ---------------------------------------------------------------- ① 默认不变


class TestDefaultUnchanged:
    def test_class_default_is_040(self):
        """**默认必须是 0.40**（2026-12-15 签字，选项丙）—— 改它属主理人签字范围。"""
        assert Settings.model_fields["COVERAGE_FLOOR"].default == 0.40

    def test_effective_value_is_resolved_from_config_not_hardcoded(self):
        """生效值来自配置层（`settings`），不是某个模块里的写死常量。"""
        assert settings.COVERAGE_FLOOR == pytest.approx(
            Settings.model_fields["COVERAGE_FLOOR"].default
        ) or settings.COVERAGE_FLOOR == pytest.approx(
            float(os.environ.get("COVERAGE_FLOOR", "0.40"))
        )


# ---------------------------------------------------------------- ② 可配置


class TestConfigurable:
    def test_env_var_overrides_the_floor(self, monkeypatch):
        """环境变量能切护栏 ⇒ 切档 = 改一个数，回滚 = 改回 0.60。"""
        monkeypatch.setenv("COVERAGE_FLOOR", "0.40")
        fresh = Settings(_env_file=None)      # 跳过 .env，只看环境变量
        assert fresh.COVERAGE_FLOOR == pytest.approx(0.40)

    def test_env_var_can_restore_the_strict_floor(self, monkeypatch):
        """回滚路径同样是一条环境变量（改回 0.60）。"""
        monkeypatch.setenv("COVERAGE_FLOOR", "0.60")
        fresh = Settings(_env_file=None)
        assert fresh.COVERAGE_FLOOR == pytest.approx(0.60)


# ---------------------------------------------------------------- ③ 只有一个真源


class TestSingleSourceOfTruth:
    def test_scoring_module_does_not_redeclare_the_floor(self):
        """`app/services/scoring.py` 不得再另立一份护栏常量。"""
        assert not hasattr(scoring, "COVERAGE_FLOOR")

    def test_aggregate_default_floor_is_none(self):
        """省略阈值 = 跟配置走（`None` 是哨兵，不是写死的 0.60）。"""
        sig = inspect.signature(scoring.aggregate)
        assert sig.parameters["coverage_floor"].default is None

    def test_no_module_hardcodes_a_coverage_floor(self):
        """除 `app/core/config.py`（唯一真源）外，`app/` 下不得再写死护栏阈值。

        这条是「不留半截」的机械保证：防止将来有人在 service 层又抄一份 0.60。
        """
        pattern = re.compile(r"(coverage_floor|COVERAGE_FLOOR)\s*[:=]\s*0\.\d+")
        offenders = []
        for path in sorted(APP_DIR.rglob("*.py")):
            if path == APP_DIR / "core" / "config.py":
                continue                      # 唯一真源，允许写默认值
            for lineno, line in enumerate(
                path.read_text(encoding="utf-8").splitlines(), 1
            ):
                if pattern.search(line):
                    rel = path.relative_to(BACKEND_DIR)
                    offenders.append(f"{rel}:{lineno}: {line.strip()}")
        assert not offenders, (
            "覆盖度护栏被写死了（唯一真源只能是 app/core/config.py）：\n"
            + "\n".join(offenders)
        )


# ---------------------------------------------------------------- ④ 护栏行为


class TestGuardrailBehavior:
    def test_aggregate_omitted_floor_follows_config(self, monkeypatch):
        """配置 0.60 ⇒ 覆盖度 0.50 的组被挡；配置 0.40 ⇒ 出分。"""
        rows, weights, levels = _half_covered_rows()

        monkeypatch.setattr(settings, "COVERAGE_FLOOR", 0.60)
        strict = aggregate(rows, weights, levels)
        assert strict.coverage == pytest.approx(0.50)
        assert strict.coverage_insufficient is True
        assert strict.score is None

        monkeypatch.setattr(settings, "COVERAGE_FLOOR", 0.40)
        relaxed = aggregate(rows, weights, levels)
        assert relaxed.coverage_insufficient is False
        assert relaxed.score == pytest.approx(90.0)

    def test_explicit_floor_wins_over_config(self, monkeypatch):
        """显式传值 = 本次调用一次性覆盖；0.0 = 不设护栏（离线实验口径）。"""
        monkeypatch.setattr(settings, "COVERAGE_FLOOR", 0.60)
        rows, weights, levels = _half_covered_rows()
        res = aggregate(rows, weights, levels, coverage_floor=0.0)
        assert res.score == pytest.approx(90.0)
        assert res.coverage_insufficient is False

    def test_band_is_suppressed_only_when_the_floor_blocks(self, monkeypatch):
        """档位随分数走：护栏挡下 ⇒ 无分无档；护栏放开 ⇒ 有分有档。"""
        rows, weights, levels = _half_covered_rows()

        monkeypatch.setattr(settings, "COVERAGE_FLOOR", 0.60)
        strict = aggregate(rows, weights, levels)
        assert assign_band(strict.score, BAND_THRESHOLDS, True) is None

        monkeypatch.setattr(settings, "COVERAGE_FLOOR", 0.40)
        relaxed = aggregate(rows, weights, levels)
        assert assign_band(relaxed.score, BAND_THRESHOLDS, True) == "优秀"

    def test_guardrail_is_independent_of_gamma_flag(self, monkeypatch):
        """护栏是一维，**不与 γ 旗耦合**（立项卡 E §3.2）。

        γ=0（coverage_product）：S_final = S×C；护栏仍只由配置决定。
        """
        rows, weights, levels = _half_covered_rows()
        monkeypatch.setattr(settings, "SCALE_RECAL_VARIANT", "coverage_product")

        monkeypatch.setattr(settings, "COVERAGE_FLOOR", 0.60)
        strict = aggregate(rows, weights, levels,
                           scale_recal_variant=settings.SCALE_RECAL_VARIANT)
        assert strict.score is None                 # γ 不改护栏

        monkeypatch.setattr(settings, "COVERAGE_FLOOR", 0.40)
        relaxed = aggregate(rows, weights, levels,
                            scale_recal_variant=settings.SCALE_RECAL_VARIANT)
        assert relaxed.score == pytest.approx(45.0)   # 90 × C(0.50)
        assert relaxed.coverage_insufficient is False
