"""锚定集标注与指标脚本的校验 ✓ ✓

## 这个测试守三件事 ✓ ✓

1. **标注文件与清单对得上** ✓ ✓ ——
   50 组、组名一字不差、档位取合法值 ✓ ✓
   ⇒ 人工标注与指标脚本之间**不许对不上号** ✓ ✓
2. **指标脚本算得对** ✓ ✓ ——
   Spearman、档位一致率、档位线拟合 ✓ ✓
   ⇒ 门槛 4 的两个数**不许是错的** ✓ ✗
3. **指标口径与产品口径一致** ✓ ✓ ——
   脚本里的 `assign_band` 与 `app.services.scoring.assign_band` **同口径** ✓ ✓
   ⇒ 指标说「达标」而产品说「不达标」⇒ 口径漂了 ✓ ✗
"""

import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "exp"))

from anchor_metrics import (  # noqa: E402
    BAND_LEVEL,
    BANDS,
    _agreement,
    assign_band,
    fit_thresholds,
    spearman,
    split_blind,
)
from app.services.scoring import assign_band as app_assign_band  # noqa: E402

LABELS = os.path.join(ROOT, "exp", "labels", "anchor50_model_side.json")
MANIFEST = os.path.join(ROOT, "exp", "samples", "manifest_anchor50.json")


def _safe(name: str) -> str:
    return "".join(("-" if ch in '/\\:*?"<>|' else ch) for ch in name).strip(". ")


class TestLabelFileIntegrity:
    """标注文件本身 ✓ ✓"""

    @pytest.fixture(scope="class")
    def labels(self):
        return json.load(open(LABELS, encoding="utf-8"))

    @pytest.fixture(scope="class")
    def manifest(self):
        return json.load(open(MANIFEST, encoding="utf-8"))

    def test_fifty_labels(self, labels):
        assert len(labels["labels"]) == 50, \
            "锚定集是 50 组 ⇒ 标注也得是 50 条"

    def test_names_match_manifest(self, labels, manifest):
        """组名与清单**一字不差** ✓ ✓

        ⚠️ 对不上号 ⇒ 指标全错 ✓ ✗ ⇒ 这里红 ✓ ✓。
        """
        want = {i["name"] for i in manifest["inputs"]}
        got = {l["name"] for l in labels["labels"]}
        assert want == got, \
            f"组名对不上：清单缺 {sorted(want - got)}；标注多 {sorted(got - want)}"

    def test_bands_are_legal(self, labels):
        """档位只能是那四个 ✓ ✓"""
        for l in labels["labels"]:
            assert l["band"] in BANDS, f"{l['name']} 的档位非法：{l['band']}"
            assert l["level"] == BAND_LEVEL[l["band"]], \
                f"{l['name']} 的档位与序数对不上"
            assert l["confidence"] in ("high", "medium", "low")

    def test_every_label_has_a_reason(self, labels):
        """每条标注都要有一句话理由 ✓ ✓

        ⚠️ 没理由的标注**没法复核** ✓ ✗ ⇒ 不许有 ✓ ✓。
        """
        for l in labels["labels"]:
            assert (l.get("why") or "").strip(), f"{l['name']} 缺理由"

    def test_band_distribution_is_usable(self, labels):
        """档位分布不能挤在一头 ✓ ✓

        ⚠️ 全是「不匹配」⇒ **拟合不出档位线** ✓ ✗
        ⇒ 说明锚定集里没有中间档的样本 ⇒ 要补样本，不是要改阈值 ✓ ✓。
        """
        from collections import Counter
        c = Counter(l["band"] for l in labels["labels"])
        assert len(c) >= 3, f"档位分布太窄：{dict(c)}"
        assert c["不匹配"] <= 40, f"「不匹配」太多了（{c['不匹配']}/50）⇒ 样本偏了"


class TestMetricsMath:
    """指标算得对不对 ✓ ✓"""

    def test_spearman_perfect(self):
        assert spearman([1, 2, 3, 4], [1, 2, 3, 4]) == pytest.approx(1.0)
        assert spearman([1, 2, 3, 4], [4, 3, 2, 1]) == pytest.approx(-1.0)

    def test_spearman_with_ties(self):
        """并列取平均秩 ✓ ✓"""
        # x 全同 ⇒ 没有秩方差 ⇒ 相关系数无定义 ⇒ 返回 None ✓ ✓
        assert spearman([1, 1, 1, 1], [1, 2, 3, 4]) is None
        # y 有并列 ⇒ 不该崩 ✓ ✓
        r = spearman([1, 2, 3, 4], [1, 1, 2, 3])
        assert r is not None and 0 < r < 1

    def test_spearman_too_few(self):
        assert spearman([1], [1]) is None
        assert spearman([1, 2], [1, 2]) is None

    def test_assign_band_matches_app(self):
        """脚本与产品的 `assign_band` **同口径** ✓ ✓

        ⚠️ 口径漂了 ⇒ 指标说达标、产品说不达标 ⇒ 门槛 4 白测 ✓ ✗。
        """
        thresholds = {"优秀": 80.0, "良好": 60.0, "一般": 40.0, "不匹配": 0.0}
        for score in (0, 25, 39.9, 40, 59.9, 60, 79.9, 80, 100):
            assert assign_band(score, thresholds) == \
                app_assign_band(score, thresholds, True), \
                f"分数 {score}：脚本与产品给了不同的档位"

    def test_fit_finds_the_ceiling(self):
        """拟合要能拿到**理论上限** ✓ ✓"""
        scored = [
            ("a", 90.0, 3), ("b", 80.0, 3), ("c", 70.0, 2),
            ("d", 60.0, 2), ("e", 50.0, 1), ("f", 40.0, 1),
        ]
        thresholds, ratio = fit_thresholds(scored)
        assert ratio == pytest.approx(1.0), \
            f"这组数据是完美可分的 ⇒ 上限该是 1.0，实际 {ratio}，线={thresholds}"

    def test_fit_on_impossible_data_is_below_one(self):
        """完全乱的数据 ⇒ 上限 < 1 ✓ ✓"""
        scored = [("a", 90.0, 1), ("b", 80.0, 1), ("c", 10.0, 3), ("d", 5.0, 3)]
        _, ratio = fit_thresholds(scored)
        assert ratio < 1.0


class TestAnchorSetFiles:
    """锚定集文件本身 ✓ ✓"""

    def test_manifest_has_fifty_unique_pairs(self):
        man = json.load(open(MANIFEST, encoding="utf-8"))
        names = [i["name"] for i in man["inputs"]]
        assert len(names) == 50
        assert len(set(names)) == 50, "组名不许重复"
        pairs = {(i["jd"], i["resume"]) for i in man["inputs"]}
        assert len(pairs) == 50, "JD×简历的组合不许重复"

    def test_sample_files_exist(self):
        man = json.load(open(MANIFEST, encoding="utf-8"))
        base = os.path.dirname(MANIFEST)
        for i in man["inputs"]:
            for key in ("jd", "resume"):
                p = os.path.join(base, i[key])
                assert os.path.exists(p), f"缺样本文件：{i[key]}"
                assert os.path.getsize(p) > 50, f"样本文件太空：{i[key]}"

    def test_group_names_are_filename_safe(self):
        """组名不许带路径分隔符等非法字符 ✓ ✓

        ⚠️ Windows 上 `UI/UX设计` 这种组名会**直接把写文件那步炸了** ✓ ✗
        ⇒ 一组失败就带塌整轮 ✓ ✗ ⇒ 这里红 ✓ ✓。
        """
        man = json.load(open(MANIFEST, encoding="utf-8"))
        for i in man["inputs"]:
            name = i["name"]
            assert _safe(name) == name, \
                f"组名带非法字符：{name}（洗完变成 {_safe(name)}）"


class TestBlindSubset:
    """盲 / 非盲子集 ✓ ✓

    ⚠️ **标注之前见过本产品分数**的组不算盲标 ✓ ✗
    ⇒ 结论必须能在**纯盲标子集**上复现，才算数 ✓ ✓。
    """

    def test_split_excludes_seen_score(self):
        labels = {"a": {"seen_score": False}, "b": {"seen_score": True}}
        scored = [("a", 80.0, 3), ("b", 70.0, 2)]
        unscored = [("b", 1)]
        bs, bu = split_blind(scored, unscored, labels)
        assert [t[0] for t in bs] == ["a"], "见过分数的组不该留在盲标子集里"
        assert [t[0] for t in bu] == [], "见过分数的组也不该留在盲标的未出分里"

    def test_agreement_math(self):
        """子集统计 = 全量统计的同一套算法 ✓ ✓"""
        scored = [("x", 85.0, 3), ("y", 65.0, 2), ("z", 45.0, 1)]
        hit, n, agree, rho = _agreement(scored, {"优秀": 80.0, "良好": 60.0,
                                                 "一般": 40.0})
        assert (hit, n) == (3, 3)
        assert abs(agree - 1.0) < 1e-9
        assert abs(rho - 1.0) < 1e-9

    def test_label_file_records_non_blind_groups(self):
        """标注文件**真的**记了哪些组不是盲标 ✓ ✓"""
        labels = json.load(open(LABELS, encoding="utf-8"))
        seen = [l for l in labels["labels"] if l.get("seen_score")]
        assert seen, "⚠️ 一组都没标 ⇒ 那 8 组见过分数的怎么算出来的？⚠️"
        assert len(seen) < len(labels["labels"]), "全是非盲 ⇒ 盲标子集是空的"

    def test_script_really_splits_blind_subset(self):
        """标签文件承诺了「脚本会单独标出来」⇒ 脚本里就**得有**那段代码 ✓ ✓

        ⚠️ 说一套做一套 ⇒ 承诺落空 ⇒ 结论会被那几组带偏却看不出来 ✓ ✗
        ⇒ 这里红 ✓ ✓。
        """
        src = open(os.path.join(ROOT, "exp", "anchor_metrics.py"),
                   encoding="utf-8").read()
        assert "split_blind" in src, "脚本里没有盲/非盲拆分 ⇒ 承诺落空了"
        assert "seen_score" in src, "脚本没读 seen_score ⇒ 拆不出来"


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-v"]))
