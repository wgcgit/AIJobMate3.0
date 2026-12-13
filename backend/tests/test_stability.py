"""稳定性采样测试 —— 锁住 PRD §稳定性的四条规则

1. must 项与权重前三项强制三次采样取中位数，采样时同时扰动锚点顺序与证据顺序。
2. 算出的分数距最近档位线小于 3 分时，自动加采到五次。
3. 三次极差超过 8 分，标低稳定，档位改区间并提示复核。
4. 相同输入 24 小时内只允许一次正式评分（这条在接口层测）。
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.services.evidence import EvidenceBlock  # noqa: E402
from app.services.judging import JudgementOutcome  # noqa: E402
from app.services.stability import (  # noqa: E402
    SAMPLES_BASE,
    SAMPLES_EXTENDED,
    _median,
    run_stability,
    sample_once,
    select_sampled_codes,
)
from app.services.structuring import StructuredRequirement  # noqa: E402


def _req(code="R01", level="core", signals=None):
    return StructuredRequirement(
        req_code=code,
        text=f"要求 {code}",
        level=level,
        paragraph="要求段",
        wording="必须",
        count=1,
        signals=signals if signals is not None else ["Java"],
        is_gate=False,
        gate_rule={},
        rubric={},
    )


def _ev(code="E01", quote="使用 Java 开发订单系统", role="主导", recent=True):
    return EvidenceBlock(
        ev_code=code,
        raw_quote=quote,
        source="工作经历",
        # 旗值从显式 end_year 推导（Task A 语义：all_before_5y = end < now-5=2021）
        # —— 不再用「not recent」间接推导（end 2025 与「5 年前」无关）。
        time_range={"start_year": 2024, "end_year": 2025, "recent_3y": recent,
                    "stale_3_to_5y": False, "all_before_5y": False},
        role=role,
        span={"start": 0, "end": 10},
        confidence="high",
        verified=1,
    )


def _aggregate(scores):
    """最简单的聚合：所有项的分数平均"""
    values = [v for v in scores.values() if v]
    if not values:
        return 0.0
    return sum(values) / len(values)


# ---------------------------------------------------------------- 采样项选取


class TestSampledCodeSelection:
    def test_must_items_are_always_sampled(self):
        reqs = [_req("R01", "must"), _req("R02", "core"), _req("R03", "nice")]
        codes = select_sampled_codes(reqs, [1.0, 5.0, 2.0])
        assert "R01" in codes

    def test_top_three_by_weight_are_sampled(self):
        reqs = [_req(f"R{i:02d}", "core") for i in range(1, 6)]
        weights = [1.0, 5.0, 4.0, 3.0, 2.0]
        codes = select_sampled_codes(reqs, weights)
        assert set(codes) == {"R02", "R03", "R04"}

    def test_must_and_top_three_are_merged_without_duplicates(self):
        """must 项同时也是权重前三 —— 不能重复出现"""
        reqs = [_req("R01", "must"), _req("R02", "core"), _req("R03", "core")]
        weights = [9.0, 5.0, 1.0]
        codes = select_sampled_codes(reqs, weights)
        assert len(codes) == len(set(codes))
        assert "R01" in codes

    def test_low_weight_items_are_not_sampled(self):
        reqs = [_req(f"R{i:02d}", "nice") for i in range(1, 6)]
        weights = [1.0, 2.0, 3.0, 4.0, 5.0]
        codes = select_sampled_codes(reqs, weights, top_n=3)
        assert "R01" not in codes


# ---------------------------------------------------------------- 中位数


class TestMedian:
    def test_odd_count(self):
        assert _median([1, 3, 5]) == 3

    def test_even_count(self):
        assert _median([1, 2, 3, 4]) == 2.5

    def test_empty(self):
        assert _median([]) == 0.0


# ---------------------------------------------------------------- 采样规则


class TestSampling:
    def test_base_sample_count_is_three(self):
        reqs = [_req("R01", "must")]
        report, _ = run_stability(reqs, [_ev()], aggregate_fn=_aggregate)
        assert report.samples == SAMPLES_BASE

    def test_near_band_edge_extends_to_five(self):
        """第 2 条：分数距最近档位线小于 3 分 → 加采到五次"""
        reqs = [_req("R01", "must")]
        # 总分正好 72，档位线 70 → 距档位线 2 < 3 → 加采
        report, _ = run_stability(
            reqs, [_ev()], aggregate_fn=lambda scores: 72.0,
            band_thresholds={"A": 70.0}, band_enabled=True,
        )
        assert report.samples == SAMPLES_EXTENDED
        assert "加采" in report.note

    def test_far_from_band_edge_stays_at_three(self):
        reqs = [_req("R01", "must")]
        report, _ = run_stability(
            reqs, [_ev()], aggregate_fn=lambda scores: 72.0,
            band_thresholds={"A": 95.0}, band_enabled=True,
        )
        assert report.samples == SAMPLES_BASE

    def test_band_edge_check_skipped_when_band_disabled(self):
        """锚定集未达标时不出档位，也就不该为档位线加采"""
        reqs = [_req("R01", "must")]
        report, _ = run_stability(
            reqs, [_ev()], aggregate_fn=_aggregate,
            band_thresholds={"A": 5.0}, band_enabled=False,
        )
        assert report.samples == SAMPLES_BASE

    def test_stable_case_is_not_flagged_low(self):
        reqs = [_req("R01", "must")]
        report, _ = run_stability(reqs, [_ev()], aggregate_fn=_aggregate)
        assert report.low is False
        assert report.range == pytest.approx(0.0)

    def test_low_stability_is_flagged_with_band_range(self):
        """第 3 条：极差超过 8 分 → 低稳定 + 档位改区间

        构造一个「角色与信号数冲突」的场景：
        主导证据只命中 1 条信号，参与证据命中 3 条。
        锚点顺序不同 → 选中不同的证据 → s 在 3（参与）与 4（主导）之间跳。
        """
        reqs = [_req("R01", "must", signals=["Java", "Spring", "MySQL"])]
        evs = [
            _ev("E01", "使用 Java 开发订单系统", role="主导"),
            _ev("E02", "使用 Java 和 Spring 和 MySQL 协助开发订单系统", role="参与"),
        ]

        def aggregate_fn(scores):
            # s=4（主导）→ 80 分；s=3（参与）→ 55 分
            return {4: 80.0, 3: 55.0}.get(scores.get("R01", 0), 0.0)

        report, _ = run_stability(
            reqs, evs, aggregate_fn=aggregate_fn,
            band_thresholds={"A": 75.0, "B": 50.0}, band_enabled=True,
        )
        assert report.range > 8.0, f"极差应超过 8 分，实际 {report.range}"
        assert report.low is True
        assert report.band_range is not None
        assert report.band_range == ("B", "A")
        assert "低稳定" in report.note
        assert "复核" in report.note

    def test_stable_case_is_not_flagged_low(self):
        """单一角色、单一证据时不该被判低稳定"""
        reqs = [_req("R01", "must", signals=["Java", "Spring", "MySQL"])]
        evs = [_ev("E01", "使用 Java 和 Spring 和 MySQL 开发订单系统", role="主导")]

        def aggregate_fn(scores):
            return {4: 80.0, 5: 90.0}.get(scores.get("R01", 0), 0.0)

        report, _ = run_stability(
            reqs, evs, aggregate_fn=aggregate_fn,
            band_thresholds={"A": 75.0, "B": 50.0}, band_enabled=True,
        )
        assert report.low is False
        assert report.range == pytest.approx(0.0)
        assert report.band_range is None

    def test_sampling_is_reproducible(self):
        """同一份输入采样两次，结果必须一样 —— 否则稳定性报告本身不可信"""
        reqs = [_req("R01", "must"), _req("R02", "core")]
        evs = [_ev("E01", "使用 Java 开发订单系统", role="主导"),
               _ev("E02", "使用 Java 协助开发订单系统", role="参与")]

        r1, s1 = run_stability(reqs, evs, aggregate_fn=_aggregate)
        r2, s2 = run_stability(reqs, evs, aggregate_fn=_aggregate)
        assert r1.scores == r2.scores
        assert s1 == s2

    def test_adopted_scores_use_median(self):
        """实际采用的 s 必须是各次采样的中位数"""
        reqs = [_req("R01", "must")]
        evs = [_ev("E01", "使用 Java 开发订单系统", role="主导"),
               _ev("E02", "使用 Java 协助开发订单系统", role="参与")]
        report, adopted = run_stability(reqs, evs, aggregate_fn=_aggregate)
        for code, values in report.item_scores.items():
            expected = int(round(_median(values)))
            assert adopted[code] == expected

    def test_unproven_item_scores_zero(self):
        """无证据的项采样恒为 0（未证明）"""
        reqs = [_req("R01", "must", signals=["Kubernetes"])]
        report, adopted = run_stability(reqs, [_ev()], aggregate_fn=_aggregate)
        assert adopted["R01"] == 0


# ---------------------------------------------------------------- 模型采样轮


class TestModelRounds:
    """采样轮接上模型。

    **注意 `_req` 的默认信号是 `["Java"]`** —— 只有 1 个信号，
    纯计算路径给的是「部分满足 / 2 分」。
    所以这里用**可控的 judge_fn** 返回固定分数，
    而不是靠纯计算的结果去推断中位数。
    """

    def _reqs(self):
        return [_req("R01", "must"), _req("R02", "core")]

    def _judge_fn(self, calls, score=2):
        """可控的采样轮判定回调 —— 记录被调了哪些项，返回固定分数。"""
        def judge_fn(r, evs, order):
            calls.append(r.req_code)
            return JudgementOutcome(
                req_code=r.req_code, state="部分满足", score=score)
        return judge_fn

    def test_base_round_reuses_given_scores(self):
        """给了基线分数 → 第 1 轮直接用它，不重算、不调模型。"""
        calls = []
        report, adopted = run_stability(
            self._reqs(), [_ev()], aggregate_fn=_aggregate,
            sampled_codes=["R01", "R02"], base_samples=3,
            base_scores={"R01": 4, "R02": 3},
            round_judge_fn=self._judge_fn(calls),
        )
        assert report.samples == 3
        # 基线轮不调；后面两轮每轮调两条 → 4 次
        assert len(calls) == 4

    def test_without_base_scores_first_round_is_perturbed(self):
        """没给基线 → 三轮都是扰动轮（纯计算路径的原有行为）。"""
        calls = []
        report, _adopted = run_stability(
            [_req("R01", "must")], [_ev()], aggregate_fn=_aggregate,
            sampled_codes=["R01"], base_samples=3,
            round_judge_fn=self._judge_fn(calls),
        )
        assert report.samples == 3
        assert len(calls) == 3

    def test_only_sampled_codes_call_the_judge_fn(self):
        """只有被采样的项才走 round_judge_fn —— 成本在那儿。"""
        calls = []
        run_stability(
            self._reqs(), [_ev()], aggregate_fn=_aggregate,
            sampled_codes=["R01"], base_samples=3,
            base_scores={"R01": 4, "R02": 3},
            round_judge_fn=self._judge_fn(calls),
        )
        # 两轮扰动，每轮只对 R01 调
        assert set(calls) == {"R01"}
        assert len(calls) == 2

    def test_adopted_score_is_median(self):
        """实际采用的是中位数 —— 离群的基线被吸收掉。

        基线 5 分、两次扰动轮各 2 分 → 中位数 2 分。
        """
        report, adopted = run_stability(
            [_req("R01", "must")], [_ev()], aggregate_fn=_aggregate,
            sampled_codes=["R01"], base_samples=3,
            base_scores={"R01": 5},
            round_judge_fn=self._judge_fn([], score=2),
        )
        assert "R01" in adopted
        assert adopted["R01"] == 2

    def test_baseline_is_one_of_the_three_samples(self):
        """基线值是三次采样之一 —— 中位数把它算进去。

        基线 4 分、两次扰动轮各 5 分与 1 分 → 三次 [4, 5, 1] → 中位数 4。
        若基线没被采进来（那一轮走纯计算，2 分），三次是 [2, 5, 1] → 中位数 2。

        ⚠️ **判定回调不能靠「第几次被调用」决定分数** ——
        扰动轮之间是**并发**的，谁先被调用取决于线程调度。
        这里改成靠「这一轮长什么样」（扰动后的证据顺序）决定：
        seed 1001 的证据顺序是 (E02, E01)、seed 1002 是 (E01, E02)，
        两轮各给一个固定分数，与调用先后无关。
        """
        calls = []
        score_by_order = {
            ("E02", "E01"): 5,
            ("E01", "E02"): 1,
        }

        def judge_fn(r, evs, order):
            calls.append(r.req_code)
            key = tuple(e.ev_code for e in evs)
            return JudgementOutcome(
                req_code=r.req_code, state="部分满足",
                score=score_by_order[key])

        report, adopted = run_stability(
            [_req("R01", "must")], [_ev("E01"), _ev("E02")], aggregate_fn=_aggregate,
            sampled_codes=["R01"], base_samples=3,
            base_scores={"R01": 4},
            round_judge_fn=judge_fn,
        )
        assert report.item_scores["R01"] == [4, 5, 1]
        assert adopted["R01"] == 4

    # ---- 成本预算：基线轮零次模型调用

    def test_base_round_makes_zero_model_calls(self):
        """**基线轮一次模型调用都不发** —— PRD §成本预算：额外调用是 2×K。

        R02 被采样但基线分数没覆盖它：基线轮**不能**顺手补一次模型调用，
        它在基线轮走纯计算。所以模型调用只发生在第 2、3 轮，每轮 2 次 = 4 次。

        ⚠️ **调用顺序不再确定** —— 扰动轮之间是**并发**的，
        谁先被调用取决于线程调度。所以这里钉的是「次数与轮次」，
        不是「先后顺序」：基线轮若调了模型，总次数会变成 5 次
        （而且第一条会是 R02）。
        """
        calls = []
        report, _adopted = run_stability(
            self._reqs(), [_ev()], aggregate_fn=_aggregate,
            sampled_codes=["R01", "R02"], base_samples=3,
            base_scores={"R01": 4},
            round_judge_fn=self._judge_fn(calls),
        )
        assert report.samples == 3
        # 两个扰动轮 × 两条要求 = 4 次；基线轮 0 次
        assert len(calls) == 4
        assert calls.count("R01") == 2
        assert calls.count("R02") == 2

    def test_unsampled_item_never_reaches_the_judge_fn(self):
        """未采样的项走纯计算 —— 一次模型调用都不该有它。"""
        calls = []
        report, adopted = run_stability(
            self._reqs(), [_ev()], aggregate_fn=_aggregate,
            sampled_codes=["R01"], base_samples=3,
            base_scores={"R01": 4, "R02": 3},
            round_judge_fn=self._judge_fn(calls),
        )
        assert "R02" not in calls
        assert set(calls) == {"R01"}
        assert len(calls) == 2
        # 未采样项取基线轮的值（3 分），不是模型给的 2 分
        assert adopted["R02"] == 3


class TestSampleOnce:
    """`sample_once` 是采样轮判定的唯一实现 —— 判定顺序只有这一份。"""

    def _judge_fn(self, calls, score=2):
        def judge_fn(r, evs, order):
            calls.append(r.req_code)
            return JudgementOutcome(
                req_code=r.req_code, state="部分满足", score=score)
        return judge_fn

    def test_base_scores_short_circuit_the_judge_fn(self):
        """基线分数命中 → 直接复用，一次模型调用都不发。"""
        calls = []
        out = sample_once(
            [_req("R01"), _req("R02")], [_ev()], 1000,
            judge_fn=self._judge_fn(calls),
            base_scores={"R01": 4, "R02": 3},
        )
        assert calls == []
        assert out.scores == {"R01": 4, "R02": 3}

    def test_only_sampled_codes_reach_the_judge_fn(self):
        """`sampled_codes` 限定哪些条走 judge_fn —— 成本在那儿。"""
        calls = []
        out = sample_once(
            [_req("R01"), _req("R02")], [_ev()], 1000,
            judge_fn=self._judge_fn(calls),
            sampled_codes=["R01"],
        )
        assert calls == ["R01"]
        assert out.scores["R01"] == 2          # judge_fn 给的
        assert out.scores["R02"] == 2          # 纯计算：命中 1 个信号 → 部分满足 2 分

    def test_without_judge_fn_is_pure_computation(self):
        """不给 judge_fn → 纯计算（默认路径，老调用不受影响）。"""
        out = sample_once([_req("R01")], [_ev()], 1000)
        assert out.scores["R01"] == 2

    def test_empty_sampled_codes_means_none_reach_the_judge_fn(self):
        """空列表 `[]` ≠ `None`：`[]` 表示一条都不走模型。

        这条要有测试锁住 —— Task 8 复审的变异（把 `[]` 当作 `None`）
        曾经让 28 条用例全绿：语义当时是对的，但没人盯着。
        """
        calls = []
        out = sample_once(
            [_req("R01")], [_ev()], 1000,
            judge_fn=self._judge_fn(calls),
            sampled_codes=[],
        )
        assert calls == []
        # 纯计算：命中 1 个信号 → 部分满足 2 分（不是 judge_fn 那个值）
        assert out.scores["R01"] == 2

    def test_none_sampled_codes_means_all_reach_the_judge_fn(self):
        """`None` 才是「不限定」—— 全部项都可以走模型。"""
        calls = []
        sample_once(
            [_req("R01"), _req("R02")], [_ev()], 1000,
            judge_fn=self._judge_fn(calls),
            sampled_codes=None,
        )
        assert calls == ["R01", "R02"]

    def test_legacy_call_signature_still_works(self):
        """老调用（位置参数 + required_signals_hit）照样能用。"""
        out = sample_once([_req("R01")], [_ev()], 1000, 2)
        assert out.scores["R01"] == 2


class TestSingleImplementation:
    """判定逻辑只有一份 —— `run_stability` 必须走 `sample_once`。"""

    def test_run_stability_delegates_to_sample_once(self, monkeypatch):
        """`run_stability` 不自己写轮次循环 —— 它调 `sample_once`。

        抄第二遍就会漂：两份实现迟早只改一份。
        """
        import app.services.stability as stability_mod

        original = stability_mod.sample_once
        seen = []

        def spy(*args, **kwargs):
            seen.append(args[2] if len(args) > 2 else kwargs.get("seed"))
            return original(*args, **kwargs)

        monkeypatch.setattr(stability_mod, "sample_once", spy)
        run_stability([_req("R01", "must")], [_ev()], aggregate_fn=_aggregate)

        assert len(seen) == 3


# ---------------------------------------------------------------- 采样轮并行


class TestParallelSampling:
    """I-7 —— 采样轮并行化。

    **并行只改「怎么调度」，不改「算什么」。**

    扰动轮（第 2..n 轮）互不依赖 —— 每一轮的输入只由自己的 seed 决定，
    不依赖别的轮，也不依赖中位数。所以它们可以同时跑。

    ⚠️ **并发度上限是 2** —— 逐项判定阶段才是 8 路并发；
    这把 key 与另外两个项目共用，在飞请求上去了就是别人的限流。
    """

    def test_the_median_is_identical_with_and_without_parallelism(self):
        """**并行前后的中位数逐位相同** —— 这条是硬约束。

        并行化只改调度：每一轮的输入（seed → 扰动）完全独立，
        合并顺序固定（按 seed 顺序）→ 分数、极差、采用的分数全一样。
        """
        reqs = [_req("R01", "must"), _req("R02", "core")]
        evs = [_ev("E01", "使用 Java 开发订单系统", role="主导"),
               _ev("E02", "使用 Java 协助开发订单系统", role="参与")]

        serial_report, serial_adopted = run_stability(
            reqs, evs, aggregate_fn=_aggregate, parallel_workers=1)
        par_report, par_adopted = run_stability(
            reqs, evs, aggregate_fn=_aggregate, parallel_workers=2)

        assert par_adopted == serial_adopted
        assert par_report.item_scores == serial_report.item_scores
        assert par_report.scores == serial_report.scores
        assert par_report.range == serial_report.range
        assert par_report.low == serial_report.low

    def test_the_two_perturbation_rounds_really_run_at_the_same_time(self):
        """两个扰动轮**必须同时在飞** —— 串行跑就不叫并行化。

        用一道「栅栏」逼它们同时到场：两个扰动轮各调一次判定回调，
        谁先到谁等着；另一个不到，栅栏就超时炸掉。
        """
        import threading

        barrier = threading.Barrier(2, timeout=10)

        def judge_fn(r, evs, order):
            barrier.wait()
            return JudgementOutcome(
                req_code=r.req_code, state="部分满足", score=2)

        run_stability(
            [_req("R01", "must")], [_ev()], aggregate_fn=_aggregate,
            sampled_codes=["R01"], base_samples=3,
            base_scores={"R01": 4},
            round_judge_fn=judge_fn,
        )

    def test_at_most_two_rounds_are_in_flight(self):
        """**并发度上限是 2** —— 不是 8，不是 21。

        这把 key 与另外两个项目共用；在飞请求上去了就是别人的限流。
        """
        import threading
        import time

        lock = threading.Lock()
        state = {"now": 0, "peak": 0}

        def judge_fn(r, evs, order):
            with lock:
                state["now"] += 1
                state["peak"] = max(state["peak"], state["now"])
            time.sleep(0.05)
            with lock:
                state["now"] -= 1
            return JudgementOutcome(
                req_code=r.req_code, state="部分满足", score=2)

        run_stability(
            [_req("R01", "must")], [_ev()], aggregate_fn=_aggregate,
            sampled_codes=["R01"], base_samples=3,
            base_scores={"R01": 4},
            round_judge_fn=judge_fn,
        )
        assert state["peak"] == 2

    def test_the_base_round_stays_serial(self):
        """基线轮**必须先跑完** —— 它是后面两轮的前置（零模型调用那一轮）。"""
        import threading

        order_seen = []
        lock = threading.Lock()

        def judge_fn(r, evs, order):
            with lock:
                order_seen.append(r.req_code)
            return JudgementOutcome(
                req_code=r.req_code, state="部分满足", score=2)

        run_stability(
            [_req("R01", "must")], [_ev()], aggregate_fn=_aggregate,
            sampled_codes=["R01"], base_samples=3,
            base_scores={"R01": 4},
            round_judge_fn=judge_fn,
        )
        # 基线轮复用基线分数 → 一次模型调用都不发 → 只有两个扰动轮调了它
        assert len(order_seen) == 2


class TestOutcomeSink:
    """I-3 —— 中位数那一轮的**完整判定结果**要交得回去。

    只换分数不换文案，报告里会同时出现
    「部分满足 1 分」配满足档文案、「部分满足 1 分」配未证明档文案，
    以及与新分数对不上的命中口径。
    """

    def test_the_sink_carries_the_whole_outcome_of_the_median_round(self):
        sink = {}
        reqs = [_req("R01", "must")]
        evs = [_ev("E01"), _ev("E02")]

        def judge_fn(r, evs_, order):
            key = tuple(e.ev_code for e in evs_)
            score = 5 if key == ("E02", "E01") else 1
            return JudgementOutcome(
                req_code=r.req_code, state="部分满足", score=score,
                reason=f"第 {score} 轮的理由", missing=f"第 {score} 轮的缺失点",
                hit_signal_count=score,
                search_trace={"hits_basis": f"第 {score} 轮的口径"})

        report, adopted = run_stability(
            reqs, evs, aggregate_fn=_aggregate,
            sampled_codes=["R01"], base_samples=3,
            base_scores={"R01": 4},
            round_judge_fn=judge_fn,
            outcome_sink=sink,
        )
        # 中位数 = 4（基线）→ 采用的是基线分 → 那一轮没有完整结果
        assert adopted["R01"] == 4
        assert "R01" not in sink

    def test_the_sink_carries_the_outcome_when_the_median_moves(self):
        """中位数**离开基线**时，交回去的是中位数那一轮的完整结果。"""
        sink = {}
        reqs = [_req("R01", "must")]
        evs = [_ev("E01"), _ev("E02")]

        def judge_fn(r, evs_, order):
            key = tuple(e.ev_code for e in evs_)
            score = 1 if key == ("E02", "E01") else 1
            return JudgementOutcome(
                req_code=r.req_code, state="部分满足", score=score,
                reason="采样轮的理由", missing="采样轮的缺失点",
                hit_signal_count=0,
                search_trace={"hits_basis": "采样轮的口径"})

        report, adopted = run_stability(
            reqs, evs, aggregate_fn=_aggregate,
            sampled_codes=["R01"], base_samples=3,
            base_scores={"R01": 5},
            round_judge_fn=judge_fn,
            outcome_sink=sink,
        )
        # 三次 [5, 1, 1] → 中位数 1（离开基线）
        assert adopted["R01"] == 1
        assert "R01" in sink
        chosen = sink["R01"]
        assert chosen.score == 1
        assert chosen.reason == "采样轮的理由"
        assert chosen.missing == "采样轮的缺失点"
        assert chosen.hit_signal_count == 0
        assert chosen.search_trace["hits_basis"] == "采样轮的口径"
