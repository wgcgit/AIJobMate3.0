"""权重档案的复用 —— PRD 用例 12

PRD §权重第 4 条：「同一 jd_hash 只允许一条记录，
重复提交命中即返回既有权重，**不重算**」。

这一层测的是「从档案行取出权重的映射」——
API 层要在跑分析之前就拿到它，所以逻辑必须独立于落库流程，
才能在不起数据库的情况下测。
"""

from app.services.persistence import extract_profile_weights


class _FakeProfile:
    """模拟 WeightProfile 行 —— 只保留被读的字段。"""

    def __init__(self, weight_profile, requirement_set_hash="abc123"):
        self.weight_profile = weight_profile
        self.requirement_set_hash = requirement_set_hash


class TestExtractProfileWeights:

    def test_none_profile_returns_none(self):
        assert extract_profile_weights(None) is None

    def test_empty_profile_returns_none(self):
        assert extract_profile_weights(_FakeProfile({})) is None
        assert extract_profile_weights(_FakeProfile(None)) is None

    def test_non_dict_returns_none(self):
        assert extract_profile_weights(_FakeProfile(["R01"])) is None

    def test_extracts_weights_and_hash(self):
        p = _FakeProfile({
            "R01": {"weight": 0.4, "level": "must"},
            "R02": {"weight": 0.6, "level": "core"},
        }, "hash-1")
        weights, h = extract_profile_weights(p)
        assert weights == {"R01": 0.4, "R02": 0.6}
        assert h == "hash-1"

    def test_skips_malformed_entries(self):
        """坏数据不能把整个档案废掉 —— 能用的那条还得能用。"""
        p = _FakeProfile({
            "R01": {"weight": 0.4},
            "R02": "不是字典",
            "R03": {"weight": "不是数字"},
        })
        weights, _ = extract_profile_weights(p)
        assert weights == {"R01": 0.4}

    def test_missing_hash_becomes_empty_string(self):
        """哈希缺失时给空串 —— 内核会拿它跟本次的要求集哈希比，
        比不上就走重算，不会误判成命中。"""
        p = _FakeProfile({"R01": {"weight": 0.4}})
        p.requirement_set_hash = None
        weights, h = extract_profile_weights(p)
        assert weights == {"R01": 0.4}
        assert h == ""
