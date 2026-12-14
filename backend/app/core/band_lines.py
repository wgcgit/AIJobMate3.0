"""档位线与 γ 变体的**配对关系** —— 防「半开」守卫 ✓ ✓

## 要防什么 ✓ ✓

覆盖合成 `S = S_raw × (γ + (1−γ)·C)` 里，**γ 改的是分数的分母** ✓ ✗
⇒ γ 一变，**所有组的分数整体缩小/平移** ✓ ✗ ⇒ **档位线必须跟着换** ✓ ✓
⇒ 「γ 换了但线没换」= **半开** ⇒ 后果是**静默错标** ✓ ✗：

| 半开组合 | 后果 |
|---|---|
| γ=0（S×C）**配** 80/60/40（现制线） | 分数普遍在 40 以下 ⇒ **几乎全部落「不匹配」** ✓ ✗ |
| γ=1（现制）**配** 35.82/26.52/9.03（γ=0 线） | 分数普遍在 60 以上 ⇒ **几乎全部落「优秀」** ✓ ✗ |

⇒ 这两种都**不是报错**，而是**静默把用户分错档** ⇒ 必须**响亮地拦住** ✓ ✓

## 守卫规则 ✓ ✓

1. 档位开关**关着** ⇒ 不校验（线不生效，随便什么值都无所谓）✓ ✓；
2. 开关**打开** ⇒ 阈值必须与**该 γ 登记在案的配对线**逐位相等 ✓ ✓；
3. 登记在案的 γ 才有配对线 ✓ ✗ —— 没登记的 γ（`coverage_blend_010` / `coverage_blend_075`）
   ⇒ **开关不许开** ✓ ✓（要用它，先按该 γ 重新拟合并登记线）✓ ✓；
4. 阈值本身必须**严格单调**（优秀 > 良好 > 一般 > 不匹配）✓ ✓ —— 「不匹配」是兜底档 ✓ ✓。

## 线从哪来 ✓ ✓

- **现制（γ=None）线 80/60/40**：PRD 的**分布线**（按分数分布切，不是按人工标注切）✓ ✓
  —— `app/core/config.py::BAND_THRESHOLDS` 的默认值 ✓ ✓；
- **γ=0 线 35.8182 / 26.5206 / 9.0297**：**γ=0 + 判定层六件的严格单调最优线** ✓ ✓
  —— 出处：`backend/exp/fcard_combo_matrix.py` 实测（2026-12-15）；
    与 E 卡「全治12」模拟值同值到两位小数（`must前置否决位_离线联合模拟_20261214.md`）✓ ✓
  （⚠️ 与 80/60/40、回校线 66.2/55.88/39.68 **三者不可直接比大小** ✓ ✗
  —— γ 改分母 ⇒ 线与 γ **必须成对切换** ✓ ✓）。

⚠️ **本模块只登记「哪条线配哪个 γ」** ✓ ✓ —— 它**不**决定「哪个 γ 更好」✓ ✓
（那是主理人的签字口径，见 `docs/V3.1-主理人待办.md` §13）✓ ✓。
"""

from __future__ import annotations

from typing import Dict, Optional

# γ 变体名（`settings.SCALE_RECAL_VARIANT`）⇒ 与它**成对**的档位线
# ⚠️ `None` = 现制（未开刻度重校旗）⇒ 配现制分布线 ✓ ✓
PAIRED_BAND_LINES: Dict[Optional[str], Dict[str, float]] = {
    None: {"优秀": 80.0, "良好": 60.0, "一般": 40.0, "不匹配": 0.0},
    # γ=0 的线：**六件判定层实测值**（2026-12-15，`exp/fcard_combo_matrix.py`
    # 严格单调拟合；与 E 卡「全治12」模拟值同值到两位小数 35.82 / 26.52 / 9.03）✓ ✓
    # ⇒ 保留四位小数：守卫按 1e-6 逐位相等比对 ⇒ 登记值必须与开关打开时填的一致 ✓ ✓
    "coverage_product": {"优秀": 35.8182, "良好": 26.5206, "一般": 9.0297, "不匹配": 0.0},
}

# 明确「**有 γ 预设、但本批没有配对线**」的变体 ⇒ 档位开关不许开 ✓ ✓
# （加新 γ 预设时必须在此二选一：登记线，或登记进这个「不许开」集合 ✓ ✓）
NO_PAIRED_LINE: frozenset = frozenset({"coverage_blend_010", "coverage_blend_075"})

_BAND_ORDER = ("优秀", "良好", "一般", "不匹配")


def _fmt(lines: Dict[str, float]) -> str:
    return " / ".join(f"{k} {lines[k]:g}" for k in _BAND_ORDER if k in lines)


def check_band_coherence(
    band_enabled: bool,
    scale_recal_variant: Optional[str],
    thresholds: Dict[str, float],
) -> None:
    """校验「档位开关 + γ 变体 + 档位线」三者**成对** ✓ ✓

    不成对 ⇒ 抛 `ValueError`（不静默）✓ ✓ —— 与「未知旗名直接抛错」同款纪律 ✓ ✓
    （`SCALE_RECAL_VARIANT` / `ALIGN_SCORE_VARIANT` / `JUDGE_SEMANTIC_BINDING`）✓ ✓。
    """
    if not band_enabled:
        # 开关关着 ⇒ 哪条线都不生效 ⇒ 不校验（现制默认就是这条路）✓ ✓
        return

    # ① 阈值四档齐全 ✓ ✓
    missing = [k for k in _BAND_ORDER if k not in (thresholds or {})]
    if missing:
        raise ValueError(
            f"档位开关已打开，但档位线缺档位：{missing}；"
            f"必须是 {_BAND_ORDER} 四档。"
        )

    # ② 严格单调（优秀 > 良好 > 一般 > 不匹配）✓ ✓
    values = [float(thresholds[k]) for k in _BAND_ORDER]
    if not all(a > b for a, b in zip(values, values[1:])):
        raise ValueError(
            "档位线必须严格单调（优秀 > 良好 > 一般 > 不匹配），当前是："
            + " / ".join(f"{k} {thresholds[k]:g}" for k in _BAND_ORDER)
        )

    # ③ γ 变体必须有登记在案的配对线 ✓ ✓
    if scale_recal_variant in NO_PAIRED_LINE:
        raise ValueError(
            f"刻度重校变体 {scale_recal_variant!r} **尚无配对档位线** ⇒ "
            f"档位开关不许打开。\n"
            f"  原因：γ 改的是分数分母，档位线必须与 γ 成对切换；"
            f"沿用别的 γ 的线会把用户**静默分错档**。\n"
            f"  做法：要么按 {scale_recal_variant!r} 重新拟合并在 "
            f"app/core/band_lines.py::PAIRED_BAND_LINES 登记，"
            f"要么保持档位开关关闭。"
        )

    expected = PAIRED_BAND_LINES.get(scale_recal_variant)
    if expected is None:
        raise ValueError(
            f"刻度重校变体 {scale_recal_variant!r} 没有登记档位线 ⇒ "
            f"档位开关不许打开（登记见 app/core/band_lines.py::PAIRED_BAND_LINES）。"
        )

    # ④ 逐位相等 ✓ ✓
    diffs = [
        (k, thresholds[k], expected[k])
        for k in _BAND_ORDER
        if abs(float(thresholds[k]) - expected[k]) > 1e-6
    ]
    if diffs:
        detail = "；".join(f"{k} 现在 {now:g}、应为 {exp:g}" for k, now, exp in diffs)
        raise ValueError(
            f"档位线与 γ 变体**不成对** ⇒ 拒绝启动（半开会静默分错档）。\n"
            f"  γ 变体：{scale_recal_variant!r}\n"
            f"  配对线：{_fmt(expected)}\n"
            f"  当前线：{_fmt(thresholds)}\n"
            f"  差异：{detail}"
        )
