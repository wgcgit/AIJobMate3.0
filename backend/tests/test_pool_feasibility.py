"""**扩样池可行性体检**（`exp/pool_feasibility.py`）的守卫 ✓✓

## 守什么 ✓✓

1. **不许写死本机绝对路径** ✓✓
2. **目标层分布不许漂** ⇒ ⇒ 锁死在 `criteria_v2_population.json`（A 28 / B 17 / C 36）⚠️
3. **「自由强对 = 0」这条事实要钉住** ⇒ ⇒ 现有宇宙里层 A/B 的对**已 100% 被用光** ⚠️⚠️⚠️
   ⇒ ⇒ **实测**：宇宙 200 对 ⇒ 强对 48 ⇒ 已用 48 ⇒ 可用 **0** ⇒ ⇒
   ⇒ ⇒ **方案丙（换抽样框）在现有宇宙里根本做不出来** ⇒ ⇒ 只能新造样本 ⚠️⚠️⚠️⚠️
4. **新造成本外推不许自相矛盾** ⇒ ⇒ 上限 ≤ 中位 ≤ 下限 ⇒ ⇒ 且都是「正数 + 需要几个 JD」✓✓
5. **「择优取用也救不了」这条要钉住** ⇒ ⇒ 只看自由对时强对率上界 = 0 ⚠️⚠️
6. **产物自洽** ⇒ ⇒ 强对可用 = 0 ⇒ ⇒ 结论必须判「不可行」⚠️⚠️
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND / "exp"))

import pool_feasibility as P  # noqa: E402

SAMPLES = BACKEND / "exp" / "samples"
HOLD = BACKEND / "exp" / "holdout"
ART = HOLD / "pool_feasibility.json"


def _inputs(name: str) -> list:
    doc = json.loads((SAMPLES / name).read_text(encoding="utf-8"))
    return doc.get("inputs") or []


def _pairs(name: str) -> set:
    return {(it["jd"], it["resume"]) for it in _inputs(name)}


def test_no_hardcoded_absolute_paths() -> None:
    """**不许写死本机绝对路径** ✓✓"""
    hits = re.findall(r"[A-Za-z]:[\\/]", Path(P.__file__).read_text(encoding="utf-8"))
    assert not hits, f"脚本里有绝对盘符：{hits}"


def test_target_layer_distribution_is_pinned() -> None:
    """**目标层分布不许漂** ⇒ ⇒ 锁在判据 V2 的固定 population ✓✓⚠️"""
    tgt = P._target_layers(str(P.DEFAULT_TARGET))
    assert tgt["层分布"] == {"A": 28, "B": 17, "C": 36}, f"目标层分布变了：{tgt['层分布']}"
    assert tgt["总组数"] == 81, f"目标组数变了：{tgt['总组数']}"
    #: ⇒ ⇒ **强对占比 = (28+17)/81 = 0.5556** ⇒ ⇒ 方案丙要追的就是这个比例 ✓✓
    assert abs(tgt["强对占比"] - 45 / 81) < 1e-9, f"强对占比算错了：{tgt['强对占比']}"


def test_free_strong_pairs_are_exhausted() -> None:
    """**🔴 自由强对 = 0** ⇒ ⇒ 现有宇宙里层 A/B 的对已 100% 被用光 ⚠️⚠️⚠️

    ⇒ ⇒ **这条是方案丙的死结**：要在现有宇宙里凑出「与留出集同分布」的池子
    ⇒ ⇒ 就得用层 A/B 的对 ⇒ ⇒ 而它们**一个都不剩** ⇒ ⇒ **必须新造样本** ⚠️⚠️⚠️⚠️
    """
    universe = _pairs("manifest_universe200.json")
    used = (_pairs("manifest_holdout81.json") | _pairs("manifest_holdout126.json")
            | _pairs("manifest_anchor50.json") | _pairs("manifest_dw40.json"))
    free = universe - used
    assert free, "自由池空了 ⇒ 连 C 层材料都没了 ⇒ 停下查框"
    #: ⇒ ⇒ **自由池的层必须全是 C** ⇒ ⇒ 用固定 population 的层名单反查 ✓✓
    pop = json.loads((HOLD / "criteria_v2_population.json").read_text(encoding="utf-8"))
    strong_groups = set((pop.get("层成员名单") or {}).get("A") or []) \
        | set((pop.get("层成员名单") or {}).get("B") or [])
    assert strong_groups, "固定 population 里没有强对组 ⇒ 正本读不出来"
    #: ⇒ ⇒ **自由池里不许有强对组** ⇒ ⇒ 否则「方案丙不可行」这条结论就变了 ⚠️⚠️
    uni_names = {it["name"] for it in _inputs("manifest_universe200.json")}
    used_names = set()
    for m in ("manifest_holdout81.json", "manifest_holdout126.json",
              "manifest_anchor50.json", "manifest_dw40.json"):
        used_names |= {it["name"] for it in _inputs(m)}
    free_names = uni_names - used_names
    assert not (free_names & strong_groups), \
        "自由池里出现了强对组 ⇒ 「强对用光」这条结论过期了 ⇒ 重新体检"


def test_extrapolation_is_monotonic() -> None:
    """**新造成本外推不许自相矛盾** ⇒ ⇒ 上限 ≤ 中位 ≤ 下限 ✓✓⚠️"""
    art = json.loads(ART.read_text(encoding="utf-8")) if ART.exists() else None
    if not art:
        import pytest
        pytest.skip("可行性产物没落盘 ⇒ 这条在本次运行里属于「没测到」")
    ex = art.get("新造成本外推") or {}
    up = ex.get("按最好的JD（上限）") or {}
    mid = ex.get("按前5个JD均值") or {}
    low = ex.get("按宇宙均值（下限）") or {}
    if not (up and mid and low):
        import pytest
        pytest.skip("外推缺档 ⇒ 这条在本次运行里属于「没测到」")
    assert up["需要的新JD数"] <= mid["需要的新JD数"] <= low["需要的新JD数"], \
        f"三档成本不是递增的：{up['需要的新JD数']} / {mid['需要的新JD数']} / {low['需要的新JD数']}"
    assert low["需要的新JD数"] >= 1, "下界也小于 1 个 JD ⇒ 外推坏了"


def test_free_only_prefix_cannot_reach_target() -> None:
    """**「择优取用也救不了」这条要钉住** ⇒ ⇒ 只看自由对时强对率上界 = 0 ⚠️⚠️"""
    art = json.loads(ART.read_text(encoding="utf-8")) if ART.exists() else None
    if not art:
        import pytest
        pytest.skip("可行性产物没落盘 ⇒ 这条在本次运行里属于「没测到」")
    sub = (art.get("择优取用上限") or {}).get("🔴只看自由对") or {}
    assert sub.get("最大强对率") == 0, f"自由对里居然有强对：{sub}"
    assert sub.get("达到目标所需 JD 数") is None, "自由对里够得到目标 ⇒ 结论过期了"
    assert "新造样本" in (sub.get("结论") or ""), f"结论措辞不对：{sub.get('结论')}"


def test_committed_artifact_is_self_consistent() -> None:
    """**产物必须自洽** ⇒ ⇒ 强对可用 = 0 ⇒ ⇒ 结论必须判「不可行」⚠️⚠️"""
    if not ART.exists():
        import pytest
        pytest.skip("可行性产物没落盘 ⇒ 这条在本次运行里属于「没测到」")
    doc = json.loads(ART.read_text(encoding="utf-8"))
    uni = doc.get("宇宙") or {}
    assert uni.get("强对可用") == 0, f"自由强对数变了：{uni.get('强对可用')}"
    free = uni.get("🔴自由对层分布") or {}
    assert free.get("A") == 0 and free.get("B") == 0, \
        f"自由对里出现层 A/B：{free}"
    assert "不可行" in (doc.get("结论") or ""), f"结论没判「不可行」：{doc.get('结论')}"
    #: ⇒ ⇒ **结论里必须点名「只能新造样本」** ⇒ ⇒ 不许含糊 ⚠️⚠️
    assert "新造" in (doc.get("结论") or ""), f"结论没点名出路：{doc.get('结论')}"
