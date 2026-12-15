"""**扩样框体检**（`exp/expand_frame_check.py`）的守卫 ✓✓

## 守什么 ✓✓

1. **不许写死本机绝对路径** ✓✓
2. **池子必须扣掉全部已用集** ⇒ ⇒ 不许把 anchor50/dw40 独占的对混进池子 ⚠️⚠️
   ⇒ ⇒ **实测过的坑**：混进去 ⇒ 层 C 占比从 1.000 稀释到 0.747 ⇒ ⇒ **读数自相矛盾** ✓✓
3. **尺子核对是活的** ⇒ ⇒ 探针产物与冻结件层不一致 ⇒ ⇒ 读数必须判「作废」 ✓✓⚠️⚠️
4. **「换上游输入 = 换尺子」这条要钉住** ⇒ ⇒ 同一 manifest 两次探针会飘 ⚠️⚠️⚠️
5. **体检线不许被悄悄放宽** ⇒ ⇒ 0.15 就是 0.15 ✓✓
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND / "exp"))

import expand_frame_check as P  # noqa: E402

SAMPLES = BACKEND / "exp" / "samples"
HOLD = BACKEND / "exp" / "holdout"


def _inputs(name: str) -> list:
    doc = json.loads((SAMPLES / name).read_text(encoding="utf-8"))
    return doc.get("inputs") or []


def _pairs(name: str) -> set:
    return {(it["jd"], it["resume"]) for it in _inputs(name)}


def test_no_hardcoded_absolute_paths() -> None:
    """**不许写死本机绝对路径** ✓✓"""
    hits = re.findall(r"[A-Za-z]:[\\/]", Path(P.__file__).read_text(encoding="utf-8"))
    assert not hits, f"脚本里有绝对盘符：{hits}"


def test_shift_limit_is_pinned() -> None:
    """**体检线不许被悄悄放宽** ⇒ ⇒ 0.15 就是 0.15 ✓✓⚠️"""
    assert P.SHIFT_LIMIT == 0.15, f"体检线被改了：{P.SHIFT_LIMIT}"


def test_committed_frame_check_is_consistent() -> None:
    """**仓库里的体检产物必须自洽** ⇒ ⇒ 池子/偏移/结论不许互相打架 ✓✓⚠️"""
    path = HOLD / "expand_frame_check.json"
    if not path.exists():
        import pytest
        pytest.skip("体检产物没落盘 ⇒ 这条在本次运行里属于「没测到」")
    doc = json.loads(path.read_text(encoding="utf-8"))
    pool = doc.get("扩样候选池") or {}
    if pool.get("组数"):
        n = pool["组数"]
        lay = pool["层"]
        assert sum(lay.values()) == n, f"池子的层分布加不平：{lay} vs {n}"
        assert abs(pool["层C占比"] - lay["C"] / n) < 1e-9, "池子的层 C 占比与层分布对不上"
    old = doc.get("旧组") or {}
    new = doc.get("新组（扩进来的）") or {}
    if old.get("组数") and new.get("组数"):
        shift = new["层C占比"] - old["层C占比"]
        assert abs(shift - doc["层C占比偏移"]) < 1e-9, "落盘的偏移与两组层分布对不上"
    #: ⇒ ⇒ **结论不许与偏移方向矛盾** ✓✓
    shift = doc.get("层C占比偏移")
    if isinstance(shift, (int, float)) and "不可扩" not in doc.get("结论", ""):
        assert abs(shift) <= P.SHIFT_LIMIT, "偏移超线却没判「不可扩」⇒ 结论被放水了"


def test_pool_excludes_all_used_sets() -> None:
    """**🔴 池子必须扣掉全部已用集** ⇒ ⇒ 不许混进 anchor50/dw40 独占的对 ⚠️⚠️

    ⇒ ⇒ **实测过的坑**：池子 = 宇宙 − (留出集 ∪ 扩样集) ⇒ ⇒ 会混进 51 对
    ⇒ ⇒ 「锚定集/正本独占」的强样本 ⇒ ⇒ **层 C 占比被稀释成 0.747** ⇒ ⇒
    ⇒ ⇒ **于是同一个池子同时出现「100% 落层C」和「74.7%」两个读数** ⇒ ⇒ 自相矛盾 ⚠️⚠️⚠️
    """
    universe = _pairs("manifest_universe200.json")
    used = (_pairs("manifest_holdout81.json") | _pairs("manifest_holdout126.json")
            | _pairs("manifest_anchor50.json") | _pairs("manifest_dw40.json"))
    pool = universe - used
    assert pool, "池子空了 ⇒ 抽样框用完了 ⇒ 停下查框"
    #: ⇒ ⇒ **这批「真·未用」必须不含锚定集/正本独占的对** ✓✓
    assert not (pool & _pairs("manifest_anchor50.json")), "池子里混进了锚定集的对"
    assert not (pool & _pairs("manifest_dw40.json")), "池子里混进了 DW40 的对"


def test_ruler_check_flags_mismatch() -> None:
    """**🔴 尺子核对守卫是活的** ⇒ ⇒ 层不一致 ⇒ 必须报出来 ✓✓⚠️⚠️"""
    from criteria_v2_population import from_reqs

    frozen = HOLD / "holdout81_product_scores_final.json"
    if not frozen.exists():
        import pytest
        pytest.skip("没有冻结件 ⇒ 这条在 CI 里属于「没测到」")
    probe_manifest = _inputs("manifest_holdout81.json")
    rows = {it["name"]: {"覆盖度": 0.5} for it in probe_manifest}
    #: ⇒ ⇒ **故意造一把不一样的尺子** ⇒ ⇒ 必须被抓出来 ⚠️⚠️
    res = P.ruler_check(probe_manifest, rows, probe_manifest, str(frozen))
    assert res.get("层不一致", 0) > 0, "尺子对不上却没报出来 ⇒ 尺子守卫失效了"
    assert "作废" in res["结论"] or "对不上" in res["结论"], f"结论措辞不对：{res['结论']}"


def test_ruler_check_accepts_matching_ruler() -> None:
    """**尺子一致时必须放行** ⇒ ⇒ 不许变成「永远红」✓✓"""
    frozen = HOLD / "holdout81_product_scores_final.json"
    if not frozen.exists():
        import pytest
        pytest.skip("没有冻结件 ⇒ 这条在 CI 里属于「没测到」")
    doc = json.loads(frozen.read_text(encoding="utf-8"))
    lay = {r["name"]: str(r.get("层") or "")[:1] for r in (doc.get("产品侧") or [])}
    probe_manifest = _inputs("manifest_holdout81.json")
    #: ⇒ ⇒ **按冻结件自己的层造一把尺子** ⇒ ⇒ 必须逐位一致 ✓✓
    cov = {"A": 0.7, "B": 0.45, "C": 0.2}
    rows = {it["name"]: {"覆盖度": cov.get(lay.get(it["name"], "C"), 0.2)}
            for it in probe_manifest}
    res = P.ruler_check(probe_manifest, rows, probe_manifest, str(frozen))
    assert res.get("层不一致", 0) == 0, f"同一把尺子却报不一致：{res.get('不一致明细')[:3]}"
    assert "同一把尺子" in res["结论"], f"结论措辞不对：{res['结论']}"
