"""**依据词全表普查**（`exp/anchor_word_census.py`）的守卫测试 ✓✓

## 守什么 ✓✓

1. **不许写死本机绝对路径** ✓✓
2. **人工初版判定表里出现的词，必须都在普查产物里** ⇒
   ⇒ 防止「判读表」与「产物」脱节（改了判读忘了重跑普查）✓✓
3. **四桶行数之和 == 取到行数合计** ⇒ 分桶不许漏行 ✓✓
4. **判读表不许出现未定义的四档判定** ⇒ 口径不许悄悄加档 ✓✓
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND / "exp"))

import anchor_word_census as C  # noqa: E402

CENSUS = BACKEND / "exp" / "holdout" / "anchor_word_census.json"
VERDICTS = {"错域", "需按域判", "依据词无关", "族对"}


def test_no_hardcoded_absolute_paths() -> None:
    """**不许写死本机绝对路径** ✓✓"""
    src = (BACKEND / "exp" / "anchor_word_census.py").read_text(encoding="utf-8")
    hits = re.findall(r"[A-Za-z]:[\\/]", src)
    assert not hits, f"脚本里有绝对盘符：{hits}"


def test_review_verdicts_are_in_the_known_set() -> None:
    """**判读表只用四档判定** ⇒ 口径不许悄悄加档 ✓✓"""
    for word, rec in C.REVIEW.items():
        assert rec.get("判定") in VERDICTS, f"未定义的判定档：{word} → {rec.get('判定')}"
        assert rec.get("理由"), f"缺判读理由：{word}"


def test_census_artifact_exists_and_buckets_add_up() -> None:
    """**产物在 + 四桶之和 == 取到行数** ⇒ 分桶不许漏行 ✓✓"""
    assert CENSUS.exists(), "普查产物不在 ⇒ 泛词表初版没有原料"
    doc = json.loads(CENSUS.read_text(encoding="utf-8"))
    buckets = doc["全表"]["人工初版分桶"]
    assert sum(buckets.values()) == doc["全表"]["行数合计"], (
        f"四桶之和 {sum(buckets.values())} != 取到行数 {doc['全表']['行数合计']}")
    assert buckets["未判读"] == 0, "还有未判读的行 ⇒ 泛词表初版不完整"


def test_review_words_all_appear_in_census() -> None:
    """**判读表里的词都必须在普查产物里** ⇒ 判读与产物不许脱节 ✓✓"""
    doc = json.loads(CENSUS.read_text(encoding="utf-8"))
    words = {r["依据词"] for r in doc["全表"]["明细"]}
    missing = sorted(set(C.REVIEW) - words)
    assert not missing, f"判读表里的词不在产物里（判读与产物脱节）：{missing}"
