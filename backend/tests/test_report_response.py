"""报告接口的组装 —— 不连数据库也能测

这段逻辑原先整个塞在端点里，着 `db` 一起，要测就得连数据库。
于是出过一次很难发现的错：

`coverage` 在函数里**算出来了**，却忘了传进 `ReportResponse`。
接口永远返回 `coverage=None` → 前端读到 0% → 「证据覆盖不足，不出分」，
有分数的报告在页面上显示成不出分。

而且前端那个测试是过的（它 mock 了接口，`coverage: 0.86` 写死在桩里）——
**这类错只有测到接口这一层才抓得住**。

所以把组装逻辑抽成纯函数 `build_report_response`，
这里用简单的替身对象喂进去，断言每个字段都到位。
"""

from types import SimpleNamespace

from app.api.v1.analysis import build_report_response


def _report(**kw):
    base = dict(
        id=7,
        score=53.84684041413781,
        coverage=0.82,
        band=None,
        stability=None,
        high_cost=0,
        degraded=0,
        # ⚠️ **这两列是新加的** ✓ ✓ —— 拦截日志与阶段耗时 ✓ ✓
        # → 替身对象**必须跟真行一样** ✓ ✗ —— 少一个字段就 AttributeError ✓ ✗
        #   （上一轮加字段时就是这么炸的 ✓ ✓ ⇒ 替身要跟着长 ✓ ✓）
        notes=[],
        stage_timings={},
    )
    base.update(kw)
    return SimpleNamespace(**base)


def _req(**kw):
    base = dict(
        id=1,
        req_code="R01",
        text="精通 Java 编程",
        level="must",
        weight=0.09,
        gate_rule=None,
        conflict=0,
        # ⚠️ **默认给一个真实的 JD 定位** ✓ ✓
        # → 不给的话每条要求都会被「无定位不展示」那条规则滤掉 ✓ ✗
        # → 那下面的用例就**测不到任何东西** ✓ ✗
        source_span={"start": 0, "end": 12, "quote": "精通 Java 编程"},
    )
    base.update(kw)
    return SimpleNamespace(**base)


def _judgement(**kw):
    base = dict(
        id=11,
        requirement_id=1,
        state="满足",
        score=5,
        reason="主导且有量化成果",
        missing=None,
        cited_ev=[],
        search_trace=None,
        gate_state=None,
        gate_reason=None,
    )
    base.update(kw)
    return SimpleNamespace(**base)


class TestCoverageIsReturned:
    """覆盖度必须回到响应里 —— 这一条曾经漏掉过。"""

    def test_coverage_present(self):
        r = build_report_response(
            _report(coverage=0.82), [_req()], [_judgement()], [], 42
        )
        assert r.coverage == 0.82, "覆盖度没回传，前端会显示 0%"

    def test_coverage_zero_is_not_none(self):
        """0 是合法值，不能被当成「没有」。"""
        r = build_report_response(
            _report(coverage=0.0), [_req()], [_judgement()], [], 42
        )
        assert r.coverage == 0.0
        assert r.coverage is not None

    def test_missing_coverage_becomes_zero(self):
        r = build_report_response(
            _report(coverage=None), [_req()], [_judgement()], [], 42
        )
        assert r.coverage == 0.0


class TestCoverageInsufficient:

    def test_low_coverage_marks_insufficient(self):
        """覆盖度**低于护栏 0.40** ⇒ 标「证据覆盖不足」⇒ 不出分 ✓ ✓。

        ⚠️ 护栏 2026-12-15 由 0.60 签字翻到 0.40 ⇒ 这里用 0.35（0.40 以下）✓ ✓
        """
        r = build_report_response(
            _report(coverage=0.35), [_req()], [_judgement()], [], 42
        )
        assert r.coverage_insufficient is True
        # 护栏以下 ⇒ **不**走低覆盖提示（那是「出了分才提示」）⇒ 两个标志互斥 ✓ ✓
        assert r.low_coverage is False

    def test_good_coverage_not_insufficient(self):
        r = build_report_response(
            _report(coverage=0.82), [_req()], [_judgement()], [], 42
        )
        assert r.coverage_insufficient is False
        assert r.low_coverage is False


class TestLowCoverageAdvisory:
    """低覆盖**提示**（PRD §聚合与护栏第 2 条乙版，2026-12-15）✓ ✓

    护栏（0.40）以下 ⇒ 不出分（`coverage_insufficient`）；
    护栏以上、提示上限（0.60）以下 ⇒ **出分但要标注**「评分仅供参考」（`low_coverage`）✓ ✓。
    """

    def test_between_floor_and_ceiling_gets_advisory(self):
        r = build_report_response(
            _report(coverage=0.50), [_req()], [_judgement()], [], 42
        )
        assert r.coverage_insufficient is False      # 出分 ✓
        assert r.low_coverage is True                # 但要标注 ✓ ✓

    def test_at_floor_is_not_insufficient(self):
        """正好等于护栏（0.40）⇒ 出分（护栏是「低于才挡」）✓ ✓。"""
        r = build_report_response(
            _report(coverage=0.40), [_req()], [_judgement()], [], 42
        )
        assert r.coverage_insufficient is False
        assert r.low_coverage is True

    def test_at_ceiling_has_no_advisory(self):
        """正好等于提示上限（0.60）⇒ 不再提示 ✓ ✓（区间是左闭右开）。"""
        r = build_report_response(
            _report(coverage=0.60), [_req()], [_judgement()], [], 42
        )
        assert r.low_coverage is False

    def test_advisory_and_insufficient_are_mutually_exclusive(self):
        """两个标志**互斥** ⇒ 同一份报告不会同时说「不出分」和「仅供参考」✓ ✓。"""
        for cov in (0.0, 0.20, 0.35, 0.40, 0.50, 0.59, 0.60, 0.82, 1.0):
            r = build_report_response(
                _report(coverage=cov), [_req()], [_judgement()], [], 42
            )
            assert not (r.coverage_insufficient and r.low_coverage), (
                f"覆盖度 {cov} 同时命中两个标志 ⇒ 报告会自相矛盾"
            )


class TestScoreAndBand:

    def test_score_returned(self):
        r = build_report_response(
            _report(score=53.84684041413781), [_req()], [_judgement()], [], 42
        )
        assert r.score == 53.84684041413781

    def test_band_enabled_follows_band_presence(self):
        r = build_report_response(
            _report(band="良好"), [_req()], [_judgement()], [], 42
        )
        assert r.band == "良好"
        assert r.band_enabled is True

    def test_band_absent_means_disabled(self):
        r = build_report_response(
            _report(band=None), [_req()], [_judgement()], [], 42
        )
        assert r.band is None
        assert r.band_enabled is False


class TestScoreRange:

    def test_no_range_when_stable(self):
        r = build_report_response(
            _report(stability={"low": False, "scores": [70, 70, 71]}),
            [_req()], [_judgement()], [], 42,
        )
        assert r.score_range is None, "稳定的分数不该给区间"

    def test_range_when_low_stability(self):
        r = build_report_response(
            _report(stability={"low": True, "scores": [60.0, 74.0]}),
            [_req()], [_judgement()], [], 42,
        )
        assert r.score_range == [60.0, 74.0]


class TestGateConclusion:

    def _with_gate(self, gate_state):
        req = _req(gate_rule={"bypassable": True})
        j = _judgement(gate_state=gate_state)
        return build_report_response(_report(), [req], [j], [], 42)

    def test_passed_is_investable(self):
        r = self._with_gate("通过")
        assert r.gate_conclusion == "可投"

    def test_failed_blocks(self):
        r = self._with_gate("不通过")
        assert r.gate_conclusion == "不可投"

    def test_unmentioned_says_cannot_confirm(self):
        r = self._with_gate("未提及")
        assert "未提及" in r.gate_conclusion
        assert "不可投" not in r.gate_conclusion

    def test_gate_summary_counts(self):
        r = self._with_gate("通过")
        assert r.gate_summary["通过"] == 1
        assert r.gate_summary["不通过"] == 0


class TestJudgementAssembly:

    def test_judgement_carries_weight_and_state(self):
        r = build_report_response(
            _report(), [_req(weight=0.09)], [_judgement(score=5, state="满足")], [], 42
        )
        assert len(r.judgements) == 1
        j = r.judgements[0]
        assert j.req_code == "R01"
        assert j.weight == 0.09
        assert j.state == "满足"
        assert j.score == 5

    def test_requirement_without_judgement_is_skipped(self):
        r = build_report_response(
            _report(), [_req()], [], [], 42
        )
        assert r.judgements == []

    def test_full_score_becomes_highlight(self):
        r = build_report_response(
            _report(), [_req()], [_judgement(score=5)], [], 42
        )
        assert len(r.highlights) == 1
        assert r.highlights[0].req_code == "R01"

    def test_partial_score_is_not_highlight(self):
        r = build_report_response(
            _report(), [_req()], [_judgement(score=3)], [], 42
        )
        assert r.highlights == []


class TestLocationlessItemsAreNotRendered:
    """PRD N2：「每项都有 JD 原文定位，无定位不展示」。

    这条规则**一直没被实现**，也没被测过 ——
    `source_span` 全链路只被搬运（结构化时填上 → 落库 → 传给前端），
    报告装配那一步**不看它** → 前端 `Report.vue` 无条件渲染 `raw_quote`。
    → 改坏了不会红。
    """

    def test_requirement_without_source_span_is_not_rendered(self):
        r = build_report_response(
            _report(), [_req(source_span=None)], [_judgement()], [], 42
        )
        assert r.judgements == [], "没有 JD 原文定位的要求项被渲染出来了"

    def test_requirement_with_source_span_is_rendered(self):
        r = build_report_response(
            _report(), [_req()], [_judgement()], [], 42
        )
        assert len(r.judgements) == 1

    def test_locationless_requirement_does_not_become_highlight(self):
        """无定位的要求项连「亮点」也不该进 —— 亮点也是要求项的一种展示。"""
        r = build_report_response(
            _report(), [_req(source_span=None)], [_judgement(score=5)], [], 42
        )
        assert r.highlights == []

    def test_gate_item_is_still_shown_even_without_source_span(self):
        """门槛项**例外** —— 门槛必须展示。

        「不可投」的结论是从门槛状态算出来的，
        而门槛状态是从 judgement 算的 —— 不展示**不会**让结论消失 ✓。
        但如果连门槛项也不展示 → 用户看到「不可投」却**看不到是哪一条** ✗
        → 那比不展示更糟 ✓ → 所以门槛**必须**展示 ✓。
        """
        r = build_report_response(
            _report(),
            [_req(gate_rule={"bypassable": False}, source_span=None)],
            [_judgement(gate_state="不通过")],
            [], 42,
        )
        assert len(r.gate_items) == 1, "门槛项被一起滤掉了 —— 用户看不到是哪一条不通过"
        assert r.gate_conclusion == "不可投", "门槛结论被「不展示」改掉了"


class TestGateItemCarriesTheSearchTrace:
    """I-6 —— 门槛项也要带检索轨迹。

    PRD §报告承诺「可展开查看检索范围」——
    判定项早就有轨迹，门槛项没有 → 用户点开「不可投」那条，
    **看不到这条到底检索了什么**。

    ⚠️ **后端只负责传，不负责筛** ——
    `search_trace` 里混着模型原文（`model_reasoning_raw`），
    筛选是前端白名单的事（`frontend/src/components/searchTrace.ts`）。
    """

    def test_gate_item_carries_the_search_trace(self):
        trace = {"query": "本科 学历", "total_in_table": 340}
        r = build_report_response(
            _report(),
            [_req(gate_rule={"bypassable": False})],
            [_judgement(gate_state="未提及", search_trace=trace)],
            [], 42,
        )
        assert len(r.gate_items) == 1
        assert r.gate_items[0].search_trace == trace

    def test_gate_item_without_a_trace_is_none(self):
        r = build_report_response(
            _report(),
            [_req(gate_rule={"bypassable": False})],
            [_judgement(gate_state="通过", search_trace=None)],
            [], 42,
        )
        assert r.gate_items[0].search_trace is None
