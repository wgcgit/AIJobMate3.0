"""**判据 V2 的「固定 population」名单**（`exp/criteria_v2_population.py`）的守卫 ✓✓

## 守什么 ✓✓⚠️

1. **不许写死本机绝对路径** ✓✓
2. **层规则不许另写一份** ⇒ ⇒ 必须复用判据脚本的 `layer_of` ✓✓
3. **名单可重算** ⇒ ⇒ 用冻结件重算的层成员必须与落盘文件**逐位相同** ✓✓
4. **🔴 钉住基线读数** ⇒ ⇒ **尺子漂了立刻红** ✓✓⚠️
   * 各层组数 **A 28 / B 17 / C 36**
   * 基线 **层 B 误升档 = 10**（记录在案的那个数）✓✓
   * 基线 **层 A 误升档 = 4**
   * **层 A + 层 B 的误升档 = 14** ⇒ ⇒ 正好等于记录在案的「全体误升档组集合 14」✓✓✓
5. **只读** ⇒ ⇒ 脚本不许碰判定逻辑（不许 import 生产判定路径之外的东西改行为）✓✓
"""
from __future__ import annotations

import io
import json
import re
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND / "exp"))

import criteria_v2_population as P  # noqa: E402
from ab_binding_criteria import layer_of  # noqa: E402

FROZEN = BACKEND / "exp" / "holdout" / "holdout81_product_scores_final.json"
POP = BACKEND / "exp" / "holdout" / "criteria_v2_population.json"


def _doc() -> dict:
    return json.loads(POP.read_text(encoding="utf-8"))


def test_no_hardcoded_absolute_paths() -> None:
    hits = re.findall(r"[A-Za-z]:[\\/]", Path(P.__file__).read_text(encoding="utf-8"))
    assert not hits, f"脚本里有绝对盘符：{hits}"


def test_layer_rule_is_shared_with_criteria() -> None:
    """**层规则不许另写一份** ⇒ ⇒ 必须就是判据脚本那个 ✓✓"""
    assert P.layer_of is layer_of


def test_roster_is_recomputable() -> None:
    """**名单可重算** ⇒ ⇒ 冻结件重算 == 落盘文件 ✓✓"""
    doc = _doc()
    rows = P.from_scores(str(FROZEN))
    roster = {lay: sorted(n for n in rows if rows[n]["层"] == lay)
              for lay in ("A", "B", "C")}
    for lay in ("A", "B", "C"):
        assert sorted(doc["层成员名单"][lay]) == roster[lay], f"层 {lay} 的名单对不上"
        assert len(doc["层成员名单"][lay]) == len(set(doc["层成员名单"][lay])), "名单里有重名"


def test_baseline_readings_are_pinned() -> None:
    """**🔴 钉住基线读数** ⇒ ⇒ 尺子漂了立刻红 ✓✓⚠️"""
    doc = _doc()
    assert doc["各层组数"] == {"A": 28, "B": 17, "C": 36}, doc["各层组数"]
    base = doc["基线固定population读数"]
    assert base["层B" if "层B" in base else "B"]["误升档"] == 10, base
    assert base["A"]["误升档"] == 4, base
    #: ⇒ ⇒ 全体误升档组集合 = 4 + 10 = **14** ⇒ ⇒ 与记录在案的那个数对上 ✓✓✓
    assert base["A"]["误升档"] + base["B"]["误升档"] == 14, base


def test_baseline_readings_recomputed_from_committed_inputs() -> None:
    """**基线读数必须能从已提交的文件重算出来** ⇒ ⇒ 不许是手抄的数 ✓✓"""
    rows = P.from_scores(str(FROZEN))
    rec = P.baseline_readings(rows, str(BACKEND / "exp" / "labels" / "holdout81_blind.json"))
    assert rec["B"]["误升档"] == 10, rec
    assert rec["A"]["误升档"] == 4, rec
    assert rec["B"]["组数"] == 17 and rec["A"]["组数"] == 28 and rec["C"]["组数"] == 36, rec


def test_band_field_uses_guard() -> None:
    """**对外档 = 带护栏 0.40** ⇒ ⇒ 层 C 里有 4 组不是「不匹配」⇒ ⇒ 别混用矩阵档 ✓✓"""
    doc = _doc()
    rows = P.from_scores(str(FROZEN))
    diff = [n for n in rows if rows[n]["档"] != rows[n]["矩阵档(冻结件)"]]
    assert diff, "冻结件里没有护栏差异 ⇒ 「两套不可混用」这条前提没了 ⇒ 停下"
    for n in diff:
        assert rows[n]["档"] == "不匹配", f"{n}：带护栏的档必须是「不匹配」"
