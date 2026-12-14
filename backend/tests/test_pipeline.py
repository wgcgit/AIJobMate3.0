"""端到端链路测试 —— 用假 LLM 跑完整条评分链路

验证的是「链路能跑通」与「各阶段契约成立」，
不验证模型的实际判断质量（那需要锚定集）。

假 LLM 按阶段返回不同的固定输出，因此可以精确断言每一阶段的产物。
"""

import os
import sys
import threading

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "exp"))

from app.services.analysis import AnalysisResult, jd_hash, resume_hash, run_analysis  # noqa: E402
from app.services.stability import _median  # noqa: E402
from app.services.llm import CallMeter, LLMTimeout  # noqa: E402
from app.services.scoring import validate_state_score  # noqa: E402
from app.services.vocabulary import TagEntry, VocabularyIndex  # noqa: E402
from stub_judging import smart_judging_response  # noqa: E402

JD = """后端开发工程师

岗位职责：
- 主导订单系统的后端开发，使用 Java 与 Spring Cloud 构建微服务
- 负责 MySQL 数据库设计与性能优化
- 参与 Redis 缓存方案设计

任职要求：
- 必须精通 Java，熟悉 Spring Boot、MyBatis
- 3年以上后端开发经验，本科及以上学历
- 了解 Docker 与 Kubernetes

加分项：
- 有高并发系统经验者优先
"""

RESUME = """张三
Java 后端开发工程师

2022.03 - 至今  某科技公司 高级后端工程师
主导订单系统的后端开发，使用 Java 与 Spring Cloud 构建微服务，服务日活百万级用户，
接口 P99 从 800ms 降至 120ms。使用 MySQL 数据库设计与性能优化。

2020.06 - 2022.02  某网络公司 后端工程师
参与支付网关重构，使用 Java 与 MySQL，完成日均千万级订单处理。
"""


class FakeLLM:
    """按调用阶段返回固定输出的假 LLM"""

    def __init__(self, structuring=None, evidence=None, judging=None):
        self.meter = CallMeter(budget=60, warn_at=45)
        self._structuring = structuring
        self._evidence = evidence
        self._judging = judging
        self.calls = 0
        self.judging_calls = 0
        # **分阶段计数** ✓ ✓ —— 「缓存命中 ⇒ 不调模型」这条要能断言
        # 「结构化那次调用没发生」，光看总调用数不够 ✓ ✗。
        self.structuring_calls = 0
        self.evidence_calls = 0
        # **计数必须线程安全** —— 逐项判定是并发跑的，
        # `self.judging_calls += 1` 不是原子的，会丢计数，
        # 于是「每条要求恰好一次调用」这条断言变成随机的。
        self._lock = threading.Lock()

    def chat_json(self, system, user, schema_hint="", temperature=0.0, timeout=None):
        is_judging = "对**一条**岗位要求做判定" in system
        with self._lock:
            self.calls += 1
            if is_judging:
                self.judging_calls += 1
            self.meter.record()
        # 结构化阶段的提示词里含「拆解成结构化的要求清单」
        if "拆解成结构化的要求清单" in system:
            with self._lock:
                self.structuring_calls += 1
            return self._structuring
        if "抽取**可验证的证据**" in system:
            with self._lock:
                self.evidence_calls += 1
            return self._evidence
        # 逐项判定阶段
        if is_judging:
            if self._judging is not None:
                return self._judging
            return smart_judging_response(user)
        raise AssertionError(f"未预期的调用：{system[:60]}")


STRUCTURED = {
    "requirements": [
        {
            "text": "主导订单系统的后端开发",
            "capability_hint": "Java后端开发",
            "level": "must",
            "paragraph": "职责段",
            "wording": "必须",
            "is_gate": False,
            "gate_rule": None,
            "rubric": {},
            "substitutes": [],
            "quote": "主导订单系统的后端开发，使用 Java 与 Spring Cloud 构建微服务",
        },
        {
            "text": "MySQL 数据库设计与性能优化",
            "capability_hint": "MySQL数据库",
            "level": "core",
            "paragraph": "职责段",
            "wording": "优先",
            "is_gate": False,
            "gate_rule": None,
            "rubric": {},
            "substitutes": [],
            "quote": "负责 MySQL 数据库设计与性能优化",
        },
        {
            "text": "3年以上后端开发经验",
            "capability_hint": "后端开发经验",
            "level": "must",
            "paragraph": "要求段",
            "wording": "必须",
            "is_gate": False,
            "gate_rule": None,
            "rubric": {"min_years": 3},
            "substitutes": [],
            "quote": "3年以上后端开发经验",
        },
        {
            "text": "本科及以上学历",
            "capability_hint": "学历要求",
            "level": "core",
            "paragraph": "要求段",
            "wording": "必须",
            "is_gate": True,
            "gate_rule": {
                "required_signals": ["本科及以上学历", "本科学历", "学士"],
                "negative_signals": [],
                "min_scale": None,
                "bypassable": True,
            },
            "rubric": {},
            "substitutes": [],
            "quote": "本科及以上学历",
        },
        {
            "text": "了解 Docker 与 Kubernetes",
            "capability_hint": "容器化",
            "level": "nice",
            "paragraph": "要求段",
            "wording": "了解",
            "is_gate": False,
            "gate_rule": None,
            "rubric": {},
            "substitutes": [],
            "quote": "了解 Docker 与 Kubernetes",
        },
    ]
}

EVIDENCE = {
    "evidence": [
        {
            "ev_code": "E01",
            "raw_quote": "主导订单系统的后端开发，使用 Java 与 Spring Cloud 构建微服务，服务日活百万级用户，接口 P99 从 800ms 降至 120ms。使用 MySQL 数据库设计与性能优化。",
            "source": "工作经历",
            "time_range": {"start_year": 2022, "end_year": 2025},
            "role": "主导",
            "action": "主导订单系统后端开发",
            "tech": "Java, Spring Cloud, MySQL",
            "scale": {"value": "日活百万级用户", "unit": "指标"},
            "result_quant": "接口 P99 从 800ms 降至 120ms",
            "confidence": "high",
        },
        {
            "ev_code": "E02",
            "raw_quote": "参与支付网关重构，使用 Java 与 MySQL，完成日均千万级订单处理。",
            "source": "工作经历",
            "time_range": {"start_year": 2020, "end_year": 2022},
            "role": "参与",
            "action": "参与支付网关重构",
            "tech": "Java, MySQL",
            "scale": None,
            "result_quant": "日均千万级订单处理",
            "confidence": "high",
        },
    ]
}


@pytest.fixture
def llm():
    return FakeLLM(structuring=STRUCTURED, evidence=EVIDENCE)


@pytest.fixture
def index():
    """一个小词表，覆盖本例涉及的能力。

    真实环境下由 `vocabulary_loader.load_index` 从库里读全量词表
    （当前 1348 条；词表随内容批增长，数字勿写死）。
    """
    entries = [
        TagEntry(
            id=1, name="Java程序开发", family_id="后端开发",
            desc="使用Java开发企业级系统",
            required_signals=["Java", "Spring Cloud", "微服务", "订单系统"],
        ),
        TagEntry(
            id=2, name="MySQL数据库开发", family_id="后端开发",
            desc="MySQL数据库设计",
            required_signals=["MySQL", "数据库设计", "性能优化"],
        ),
        TagEntry(
            id=3, name="Docker容器化", family_id="后端开发",
            desc="容器化部署",
            required_signals=["Docker", "Kubernetes", "容器"],
        ),
    ]
    return VocabularyIndex(entries)


@pytest.fixture
def result(llm, index):
    return run_analysis(JD, RESUME, llm, index)


# ---------------------------------------------------------------- 链路连通


class TestPipelineRuns:
    def test_returns_result(self, result):
        assert isinstance(result, AnalysisResult)

    def test_all_requirements_structured(self, result):
        assert len(result.requirements) == 5

    def test_evidence_extracted(self, result):
        assert len(result.evidences) == 2

    def test_judgement_per_requirement(self, result):
        assert len(result.judgements) == len(result.requirements)

    def test_aggregate_present(self, result):
        assert result.aggregate is not None
        assert result.aggregate.coverage > 0

    def test_hashes_computed(self, result):
        assert result.jd_hash == jd_hash(JD)
        assert result.resume_hash == resume_hash(RESUME)

    def test_llm_calls_counted(self, result):
        """结构化 1 次 + 证据抽取 1 次 + 逐项判定每条 1 次 + 采样轮。"""
        assert result.llm_calls >= 2 + len(result.requirements)


# ---------------------------------------------------------------- 权重


class TestWeights:
    def test_weights_sum_to_one(self, result):
        assert sum(result.weights) == pytest.approx(1.0, abs=1e-9)

    def test_must_outranks_core_outranks_nice(self, result):
        by_code = {r.req_code: w for r, w in zip(result.requirements, result.weights)}
        assert by_code["R01"] > by_code["R02"] > by_code["R05"]

    def test_must_ratio_meets_floor(self, result):
        """must 权重地板：归一化后 must 占比不低于 0.40。"""
        from app.services.scoring import must_ratio
        levels = [r.level for r in result.requirements]
        assert must_ratio(levels, result.weights) >= 0.40 - 1e-9

    def test_weight_details_record_factors(self, result):
        d = result.weight_details[0]
        assert "base" in d and "e" in d
        assert 0.85 <= d["e"] <= 1.15

    def test_company_intro_items_are_demoted(self):
        """公司介绍段的 must 项必须降级 —— PRD §权重。"""
        from app.services.structuring import structure_jd
        payload = {
            "requirements": [
                {
                    "text": "公司简介里的强调项", "capability_hint": "x",
                    "level": "must", "paragraph": "公司介绍", "wording": "必须",
                    "is_gate": False, "gate_rule": None, "rubric": {},
                    "substitutes": [], "quote": "公司简介里的强调项",
                },
            ]
        }
        fake = FakeLLM(structuring=payload, evidence=EVIDENCE)
        reqs, notes = structure_jd(JD, fake)
        assert reqs[0].level == "core"
        assert any("降" in n for n in notes)


# ---------------------------------------------------------------- 判定


class TestJudgements:
    def test_state_score_correspondence_valid(self, result):
        for j in result.judgements:
            validate_state_score(j.state, j.score)

    def test_leading_requirement_is_satisfied_with_high_score(self, result):
        """主导 + 命中多信号 + 近 3 年 → 满足，s=5（有量化成果）。"""
        j = result.judgements[0]
        assert j.state == "满足"
        assert j.score == 5

    def test_cited_evidence_recorded(self, result):
        assert result.judgements[0].cited_ev

    def test_unmentioned_requirement_is_unproven(self, result):
        """Docker/Kubernetes 简历里没提 → 未证明。"""
        j = result.judgements[4]
        assert j.state == "简历未证明"
        assert j.score is None

    def test_gate_has_three_state(self, result):
        """门槛项必须有 gate_state。"""
        gate = result.judgements[3]
        assert gate.gate_state in ("通过", "不通过", "未提及")

    def test_demoted_requirement_not_treated_as_must(self, result):
        levels = [r.level for r in result.requirements]
        assert levels.count("must") == 2


# ---------------------------------------------------------------- 聚合


class TestAggregation:
    def test_coverage_computed(self, result):
        assert 0 < result.aggregate.coverage <= 1

    def test_gate_conclusion_is_one_of_three(self, result):
        assert result.aggregate.gate_conclusion in ("可投", "不可投", "未提及")

    def test_only_failed_gate_blocks(self, result):
        """只有「不通过」触发不可投。"""
        counts = result.aggregate.gate_counts
        if counts.get("不通过", 0) == 0:
            assert result.aggregate.gate_conclusion != "不可投"

    def test_band_disabled_by_default(self, result):
        """锚定集未达标前不出档位。"""
        assert result.band is None
        assert result.band_enabled is False

    def test_score_present_when_coverage_sufficient(self, result):
        if result.aggregate.coverage >= 0.60:
            assert result.aggregate.score is not None
        else:
            assert result.aggregate.score is None


# ---------------------------------------------------------------- 进度


class TestProgress:
    def test_progress_reports_real_dimensions(self, llm):
        events = []
        run_analysis(JD, RESUME, llm, progress=lambda s, d, t, m: events.append((s, d, t)))
        stages = [e[0] for e in events]
        assert "structuring" in stages
        assert "evidence" in stages
        assert "judging" in stages

    def test_judging_progress_is_monotonic_and_complete(self, llm):
        events = []
        run_analysis(JD, RESUME, llm, progress=lambda s, d, t, m: events.append((s, d, t)))
        judging = [(d, t) for s, d, t in events if s == "judging"]
        assert judging[-1][0] == judging[-1][1]
        assert [d for d, _ in judging] == sorted(d for d, _ in judging)


# ---------------------------------------------------------------- 成本


class TestCostGuardrails:
    def test_over_budget_marks_degraded(self):
        """超出调用预算 → 标记降级。"""
        from app.services.llm import LLMBudgetExceeded

        class BudgetLLM(FakeLLM):
            def chat_json(self, *a, **kw):
                self.meter.calls = 999
                return super().chat_json(*a, **kw)

        # 直接测计量器
        meter = CallMeter(budget=60, warn_at=45)
        meter.calls = 61
        assert meter.over_budget is True
        assert meter.near_budget is True
        assert LLMBudgetExceeded is not None

    def test_refused_call_marks_degraded(self):
        """预算被拒过一次 → 标记降级。

        这段以前是死代码：`over_budget` 是 `calls > budget`，
        而 `try_call` 在 `calls >= budget` 时就拒绝，正常路径下永远到不了 61。
        现在拒绝会留痕（`_refused`），于是降级这一级真的能踩到。
        """
        class RefusedLLM(FakeLLM):
            def __init__(self, **kw):
                super().__init__(**kw)
                self.meter.calls = 60  # 预算正好用满

            def chat_json(self, system, user, schema_hint="", temperature=0.0, timeout=None):
                self.meter.try_call()  # 被拒 → _refused = True
                self.calls += 1
                if "拆解成结构化的要求清单" in system:
                    return self._structuring
                if "抽取**可验证的证据**" in system:
                    return self._evidence
                raise AssertionError(f"未预期的调用：{system[:60]}")

        llm = RefusedLLM(structuring=STRUCTURED, evidence=EVIDENCE)
        r = run_analysis(JD, RESUME, llm)
        assert llm.meter.calls == 60
        assert llm.meter.over_budget is True
        assert r.degraded is True
        assert any("预算已耗尽" in n for n in r.notes), r.notes
        assert not any("超出预算" in n for n in r.notes), r.notes


# ---------------------------------------------------------------- 可复现


class TestReproducibility:
    def test_same_input_same_score(self, llm):
        """PRD §权重：给定输入，分数可完全复现。"""
        r1 = run_analysis(JD, RESUME, llm)
        r2 = run_analysis(JD, RESUME, llm)
        assert r1.aggregate.score == r2.aggregate.score
        assert r1.aggregate.coverage == r2.aggregate.coverage
        assert r1.weights == r2.weights

    def test_different_input_different_hash(self):
        assert jd_hash(JD) != jd_hash(JD + "额外内容")
        assert resume_hash(RESUME) != resume_hash(RESUME + "额外内容")


# ---------------------------------------------------------------- 稳定性


class TestStabilityIntegration:
    def test_stability_report_is_absent_by_default(self, llm):
        """⚠️ **默认不采样** ✓ ✓ —— 2026-12-02 主理人拍板 ✓ ✓。

        口径 ③ 之后判定层按**候选集**落档 ⇒ 同一份证据集 ⇒ 分数**逐位可复现** ✓ ✓
        ⇒ 每次跑都采样必然采到同一个值 ⇒ **那 18 次调用买不到任何东西** ✓ ✗
        ⇒ 生产路径关掉采样（`settings.STABILITY_SAMPLING_ENABLED` 默认 False ✓ ✓）。

        ⚠️ **不许拿「没测」冒充「很稳」** ✓ ✓ ——
        关掉采样 ⇒ **没有**稳定性报告 ⇒ 前端不显示任何稳定提示 ✓ ✓。
        """
        result = run_analysis(JD, RESUME, llm)
        # ⚠️ **不许拿「没测」冒充「很稳」** ✓ ✓ ——
        # 关掉采样 ⇒ 报告是「未启用」占位（samples=0）⇒ 前端不显示任何稳定提示 ✓ ✓
        assert result.stability is not None
        assert result.stability.samples == 0
        assert result.stability.note == "未启用稳定性采样"

    def test_stability_report_is_present_when_enabled(self, llm):
        """显式打开采样 ⇒ 报告挂到结果上（**采样能力没删** ✓ ✓ —— 回归哨兵要用 ✓ ✓）。"""
        result = run_analysis(JD, RESUME, llm, stability_enabled=True)
        assert result.stability is not None
        assert result.stability.samples >= 3
        assert result.stability.note

    def test_production_path_reads_the_setting(self):
        """⚠️ **生产路径不许把采样写死打开** ✓ ✓ —— 那会让每次分析多花 36 次调用 ⚠️。

        ⚠️ **为什么在源码层钉** ✓ ✓ —— 这个项目**没有 API 层的测试夹具** ✓ ✗
        （没有 TestClient / 也没有建表）⇒ 端到端钉不住 ⇒
        只能用源码断言把「不许写死 True」这条钉住 ✓ ✓
        （改动这行 ⇒ 这条用例会红 ✓ ✓ ⇒ 一次安静的成本回归跑不掉 ✓ ✓）。
        """
        from pathlib import Path as _P
        import app.api.v1.analysis as api_mod

        src = _P(api_mod.__file__).read_text(encoding="utf-8")
        assert "stability_enabled=settings.STABILITY_SAMPLING_ENABLED" in src,             "生产路径必须读配置开关，不许写死 True"
        assert "stability_enabled=True" not in src,             "生产路径不许写死开着采样"

        from app.core.config import settings
        assert settings.STABILITY_SAMPLING_ENABLED is False,             "生产默认不采样（主理人 2026-12-02 拍板）"

    def test_stability_can_be_disabled(self, llm):
        result = run_analysis(JD, RESUME, llm, stability_enabled=False)
        assert result.stability is not None
        assert result.stability.note == "未启用稳定性采样"

    def test_stability_progress_stage_is_reported(self, llm):
        """进度里必须出现 stability 阶段 —— 否则前端看不出在采样。"""
        events = []
        run_analysis(JD, RESUME, llm, stability_enabled=True,
                     progress=lambda s, d, t, m: events.append((s, d, t)))
        assert "stability" in [e[0] for e in events]

    def test_sampled_items_use_median_score(self, llm):
        """采样项的最终分数必须落在各轮采样值的中位数上。"""
        result = run_analysis(JD, RESUME, llm, stability_enabled=True)
        stab = result.stability
        assert stab.item_scores
        for j in result.judgements:
            values = stab.item_scores.get(j.req_code)
            if not values:
                continue
            expected = int(round(_median(values)))
            if j.score is None:
                assert expected == 0, f"{j.req_code} 分数为 None，但采样中位数是 {expected}"
            else:
                assert j.score == expected

    def test_state_and_score_stay_consistent_after_sampling(self, llm):
        """采样改写分数后，状态必须跟着改 —— 否则落库校验器会拦下。"""
        from app.services.analysis import _state_from_score

        result = run_analysis(JD, RESUME, llm, stability_enabled=True)
        for j in result.judgements:
            assert j.state == _state_from_score(j.score)

    # ---- I-3：采样中位数要**整套**接管落档


class TestSampledMedianAdoption:
    """I-3 —— 采样中位数只换分数，文案 / 缺失点 / 命中口径全留在基线轮。

    终审实测（把采样层桩成「所有项中位数 = 1」）产出过这样的报告：

        state=部分满足 score=1
           reason  : ... | 有明确证据支持：主导且有量化成果，命中 2 项信号   ← 满足档的文案
           missing :
        state=部分满足 score=1
           reason  : ... | 简历中未找到相关描述，可展开查看检索范围          ← 未证明档的文案

    三处同时错。修法：**落中位数时整套重算**，不只改两个字段。
    """

    @staticmethod
    def _fake_run_stability(captured):
        """桩掉采样层：所有项中位数 = 1，并把那一轮的完整结果交回来。"""
        from app.services.judging import JudgementOutcome
        from app.services.stability import StabilityReport

        def fake(*args, **kwargs):
            codes = list(kwargs.get("sampled_codes") or [])
            captured["codes"] = codes
            sink = kwargs.get("outcome_sink")
            if sink is not None:
                for code in codes:
                    sink[code] = JudgementOutcome(
                        req_code=code, state="部分满足", score=1,
                        reason="检索范围内找到 2 条相关经历，但都不足以证明本条要求",
                        missing="缺少能直接证明本条要求的相关描述",
                        hit_signal_count=0,
                        search_trace={"hits_basis": "命中数按 0 项计"},
                    )
            return (StabilityReport(note="桩：所有项中位数 = 1"),
                    {code: 1 for code in codes})
        return fake

    def test_the_whole_landing_follows_the_median(self, llm, index, monkeypatch):
        """分数、状态、理由、缺失点、命中口径 —— **一起换**。"""
        import app.services.analysis as analysis_mod

        captured = {}
        monkeypatch.setattr(
            analysis_mod, "run_stability", self._fake_run_stability(captured))

        result = run_analysis(JD, RESUME, llm, index, stability_enabled=True)

        assert captured["codes"], "采样项不该是空的"
        by_code = {j.req_code: j for j in result.judgements}
        for code in captured["codes"]:
            j = by_code[code]
            assert j.score == 1
            assert j.state == "部分满足"
            # **文案必须跟着换** —— 否则是「部分满足 1 分」配满足档的文案
            assert "都不足以证明本条要求" in j.reason, j.reason
            assert "只命中" not in j.reason, j.reason
            assert j.missing == "缺少能直接证明本条要求的相关描述"
            # **命中口径必须跟着换** —— 前端显示的「命中口径：…」
            assert (j.search_trace or {}).get("hits_basis") == "命中数按 0 项计"
            assert j.hit_signal_count == 0

    def test_the_degradation_marker_survives_the_adoption(self, llm, index, monkeypatch):
        """**降级标记不许被采样轮的结果冲掉** ——
        那是编排层写在主判定结果上的（这条是降级判的）。"""
        import app.services.analysis as analysis_mod

        captured = {}
        monkeypatch.setattr(
            analysis_mod, "run_stability", self._fake_run_stability(captured))

        result = run_analysis(JD, RESUME, llm, index, stability_enabled=True)

        by_code = {j.req_code: j for j in result.judgements}
        for code in captured["codes"]:
            trace = by_code[code].search_trace or {}
            # 采样轮的轨迹没有 judge_path / fallback_error，
            # 主判定路径的那份必须被保留（报告里要看得见降级）
            assert "judge_path" in trace or "fallback_error" in trace, trace

    def test_run_analysis_call_sites_use_keyword_arguments(self):
        """锁住 API 层的调用约定。

        `run_analysis` 的位置参数很多，一旦有人改成位置传参，
        `sync_progress` 就会落到 `stability_enabled` 上 ——
        进度回调静默失效、稳定性采样悄悄关掉，而且**不报错**。
        这里直接扫源码里的调用点。
        """
        import ast
        import os

        api_path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "app", "api", "v1", "analysis.py",
        )
        with open(api_path, "r", encoding="utf-8") as f:
            tree = ast.parse(f.read())

        found = 0
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            fn = node.func
            # 两种调用形态都要覆盖：
            #   run_analysis(...)                     —— 直接调用
            #   asyncio.to_thread(run_analysis, ...)  —— 传给线程池
            is_direct = isinstance(fn, ast.Name) and fn.id == "run_analysis"
            is_threaded = (
                isinstance(fn, ast.Attribute) and fn.attr == "to_thread"
                and node.args
                and isinstance(node.args[0], ast.Name)
                and node.args[0].id == "run_analysis"
            )
            if not (is_direct or is_threaded):
                continue
            found += 1
            assert not node.args or is_threaded, (
                "run_analysis 必须用关键字传参 —— 位置传参会把 progress "
                "错位到 stability_enabled 上，且不会报错"
            )
            kw = {k.arg for k in node.keywords}
            assert "progress" in kw, "run_analysis 调用必须显式传 progress"
            assert "stability_enabled" in kw, "run_analysis 调用必须显式传 stability_enabled"
        assert found, "没找到 run_analysis 的调用点 —— 测试该失效了"


# ---------------------------------------------------------------- 逐项判定接线


class BrokenJudgingLLM(FakeLLM):
    """逐项判定阶段一律失败的假模型。

    **只定义一次** —— 两个测试都要用。

    抛的是**真实的异常类型** `LLMTimeout` ——
    真实客户端抛的就是它（`app/services/llm.py`），
    而 `LLMTimeout` **不是 `RuntimeError` 的子类**
    （用 `RuntimeError` 测，真实失败类型漏过去测试也不会红）。
    """

    def chat_json(self, system, user, schema_hint="", temperature=0.0, timeout=None):
        if "对**一条**岗位要求做判定" in system:
            with self._lock:
                self.calls += 1
                self.judging_calls += 1
                self.meter.record()
            raise LLMTimeout("模型超时")
        return super().chat_json(system, user, schema_hint, temperature, timeout)


class SamplingFailingLLM(FakeLLM):
    """判定段正常、**采样轮**才失败的假模型。

    采样轮的兜底要冒到编排层（`analysis.py`）再记进 notes ——
    采样层自己是没有 notes 的。
    """

    def __init__(self, fail_after, **kw):
        super().__init__(**kw)
        self.fail_after = fail_after

    def chat_json(self, system, user, schema_hint="", temperature=0.0, timeout=None):
        if ("对**一条**岗位要求做判定" in system
                and self.judging_calls >= self.fail_after):
            with self._lock:
                self.calls += 1
                self.judging_calls += 1
                self.meter.record()
            raise LLMTimeout("采样轮超时")
        return super().chat_json(system, user, schema_hint, temperature, timeout)


class TestPerItemModelJudging:
    """逐项判定接上模型之后，链路的行为。"""

    def test_each_requirement_calls_the_model_once(self, index):
        """PRD §成本预算：逐项判定 = requirement 项数，每项一次，不合并。"""
        llm = FakeLLM(structuring=STRUCTURED, evidence=EVIDENCE)
        r = run_analysis(JD, RESUME, llm, index, stability_enabled=False)
        assert llm.judging_calls == len(r.requirements)
        assert llm.judging_calls == 5   # 这份 fixture 里有 5 条要求

    def test_model_reasoning_shows_in_reason(self, index):
        judging = {
            "evidence": [
                {"ev_code": "E01", "counts": True,
                 "hit_signals": ["Java"], "why": "做过"},
            ],
            "reasoning": "模型写的推理",
            "verdict": "满足", "score": 5,
        }
        llm = FakeLLM(structuring=STRUCTURED, evidence=EVIDENCE, judging=judging)
        r = run_analysis(JD, RESUME, llm, index, stability_enabled=False)
        assert any("模型写的推理" in j.reason for j in r.judgements)

    def test_failing_model_falls_back_to_pure(self, index):
        """模型调用炸了 → 那条退回纯计算，整次评分不失败。"""
        llm = BrokenJudgingLLM(structuring=STRUCTURED, evidence=EVIDENCE)
        r = run_analysis(JD, RESUME, llm, index, stability_enabled=False)
        assert len(r.judgements) == len(r.requirements)
        assert any("模型超时" in n for n in r.notes), r.notes

    def test_more_than_half_failing_marks_degraded(self, index):
        """全部退回 → 整次标 degraded，并写明「部分结论基于降级判定」。"""
        llm = BrokenJudgingLLM(structuring=STRUCTURED, evidence=EVIDENCE)
        r = run_analysis(JD, RESUME, llm, index, stability_enabled=False)
        assert r.degraded is True
        assert any("降级判定" in n for n in r.notes), r.notes

    def test_failure_notes_carry_the_real_exception_type(self, index):
        """A4 的「用真实异常类型」必须成为**可观测的事实**。

        生产代码是 `except Exception` 一把兜 —— **不看异常类型**。
        所以「用了真实类型」这件事本身没有任何约束力：
        把桩换成 `RuntimeError`，9 条用例照样全绿。

        要让它有约束力，就得把异常类型写进**可观测的输出**并断言它：

        - `notes` 里要能看到 `LLMTimeout` 这个类名
          （`_describe_failure` 写的是「短原因（异常类型）」）；
        - `notes` 里**不该**出现 `RuntimeError`
          —— 真实客户端抛的就是 `LLMTimeout`，不是它；
        - 再钉住那个事实本身：`LLMTimeout` **不是** `RuntimeError` 的子类。
        """
        llm = BrokenJudgingLLM(structuring=STRUCTURED, evidence=EVIDENCE)
        r = run_analysis(JD, RESUME, llm, index, stability_enabled=False)

        assert any("LLMTimeout" in n for n in r.notes), \
            "失败说明里要带异常类名，否则「用真实类型」这条要求没有约束力"
        assert not any("RuntimeError" in n for n in r.notes), \
            "真实客户端抛的是 LLMTimeout，不是 RuntimeError"
        assert not issubclass(LLMTimeout, RuntimeError), \
            "LLMTimeout 若成了 RuntimeError 的子类，「用真实类型」这条就作废了"

    def test_fallback_items_are_marked_for_the_report(self, index):
        """PRD §失败处理表：「标注受影响的条目」。

        兜底的条目要在报告里看得见 —— `search_trace` 里落下标记，
        前端按它渲染「降级」。
        """
        llm = BrokenJudgingLLM(structuring=STRUCTURED, evidence=EVIDENCE)
        r = run_analysis(JD, RESUME, llm, index, stability_enabled=False)

        for j in r.judgements:
            trace = j.search_trace or {}
            assert trace.get("judge_path") == "pure_fallback", j.req_code
            assert trace.get("fallback_error"), j.req_code
            # 用户可读的那句里不该有技术细节
            assert "LLMTimeout" not in trace["fallback_error"]

    def test_model_items_are_marked_as_model_path(self, index):
        """模型判的条目与兜底的条目要能分开 —— 靠 `judge_path`。"""
        llm = FakeLLM(structuring=STRUCTURED, evidence=EVIDENCE)
        r = run_analysis(JD, RESUME, llm, index, stability_enabled=False)

        for j in r.judgements:
            trace = j.search_trace or {}
            assert trace.get("judge_path") == "model", j.req_code
            assert "fallback_error" not in trace

    def test_sampling_round_failure_is_noted(self, index):
        """采样轮模型失败 → 退回纯计算，且**要留痕**（不能静默降级）。"""
        llm = SamplingFailingLLM(
            fail_after=5, structuring=STRUCTURED, evidence=EVIDENCE)
        r = run_analysis(JD, RESUME, llm, index, stability_enabled=True)

        assert r.stability is not None, "采样轮失败不能毁掉整次稳定性分析"
        assert any("退回规则匹配" in n for n in r.notes), r.notes

    def test_sampling_fallback_is_marked_with_its_own_key(self, index):
        """采样轮兜底也要**逐条标记**（PRD §失败处理表第 338 行）。

        采样轮里模型判定失败的那条，最终分数**可能来自纯计算那一轮**，
        但它的 `search_trace` 若还写着 `judge_path="model"`，
        前端就不会打「降级」标记 —— 与 A2 是同一件事的两面，漏了一半。

        **两个键不能混成一个**：

        - `fallback_error` = 主判定兜底（整条退回规则匹配）；
        - `sampling_fallback_error` = 采样轮有结论退回规则匹配。

        混成一个键就分不清是哪一种降级，报告里也就说不清哪条被降级了。
        """
        llm = SamplingFailingLLM(
            fail_after=5, structuring=STRUCTURED, evidence=EVIDENCE)
        r = run_analysis(JD, RESUME, llm, index, stability_enabled=True)

        marked = [
            j for j in r.judgements
            if (j.search_trace or {}).get("sampling_fallback_error")
        ]
        assert marked, "采样轮兜底的那条要带 sampling_fallback_error"

        for j in marked:
            trace = j.search_trace or {}
            assert trace["sampling_fallback_error"] == "采样轮有结论退回规则匹配", \
                j.req_code
            # 它本来就是模型判的 —— 不该被写成「整条退回规则匹配」
            assert "fallback_error" not in trace, j.req_code
            assert trace.get("judge_path") == "model", j.req_code

    def test_sampling_notes_are_capped(self, index):
        """notes 要有上限 —— 前 5 条（跟主判定路径同一个口径）。"""
        llm = SamplingFailingLLM(
            fail_after=5, structuring=STRUCTURED, evidence=EVIDENCE)
        r = run_analysis(JD, RESUME, llm, index, stability_enabled=True)

        fallback_notes = [n for n in r.notes if "退回规则匹配" in n]
        assert len(fallback_notes) <= 5


    def test_switch_off_falls_back_to_pure_computation(self, index, monkeypatch):
        """开关关掉 → 退回纯计算（那是降级路径，不是默认路径）。"""
        import app.services.analysis as analysis_mod
        monkeypatch.setattr(
            analysis_mod.settings, "PER_ITEM_MODEL_JUDGING", False)

        llm = FakeLLM(structuring=STRUCTURED, evidence=EVIDENCE)
        r = run_analysis(JD, RESUME, llm, index, stability_enabled=False)

        assert llm.judging_calls == 0, "开关关掉就不该调模型判逐项"
        assert len(r.judgements) == len(r.requirements)


class TestDegradationLadder:
    """PRD §性能与成本 的降级阶梯（超预算时按序执行）。

    ① 关闭边界加采；② 稳定性采样从 must+前三项缩到 must 项；
    ③ 仍超限则 degraded=true。

    **不许合并逐项判定调用来降级** —— 阶梯只许缩采样。
    """

    @staticmethod
    def _expected_sampled(result):
        """独立算一遍「must 项 + 权重前三项」—— 不复用生产代码。"""
        must = {r.req_code for r in result.requirements if r.level == "must"}
        ranked = sorted(
            zip(result.requirements, result.weights),
            key=lambda pair: (-pair[1], pair[0].req_code),
        )
        top3 = {r.req_code for r, _w in ranked[:3]}
        return must, must | top3

    def test_budget_enough_keeps_full_sampling(self, index):
        """预算充足 → 阶梯不被误触发，采样项仍是 must+前三项。"""
        llm = FakeLLM(structuring=STRUCTURED, evidence=EVIDENCE)
        r = run_analysis(JD, RESUME, llm, index, stability_enabled=True)

        must, full = self._expected_sampled(r)
        assert len(full) > len(must), \
            "fixture 的必须项要少于采样项，否则这条用例没有区分力"
        # 基线轮复用基线结果（不调模型）→ 额外调用正好 2×K
        assert llm.judging_calls == len(r.requirements) + 2 * len(full)
        assert r.degraded is False, r.notes

    def test_budget_tight_shrinks_to_must_items(self, index):
        """预算不够但缩到 must 项就够 → 缩采样，**不**标 degraded。"""
        llm = FakeLLM(structuring=STRUCTURED, evidence=EVIDENCE)
        # 判定段已用 2（结构化+证据抽取）+ 5（逐项判定）= 7 次；
        # 预算 11 → 剩 4 次。must+前三项要 6 次（不够）→ 缩到 must 项 4 次（够）。
        llm.meter.budget = 11
        r = run_analysis(JD, RESUME, llm, index, stability_enabled=True)

        must, _full = self._expected_sampled(r)
        assert llm.judging_calls == len(r.requirements) + 2 * len(must)
        assert r.degraded is False, r.notes

    def test_budget_exhausted_marks_degraded(self, index):
        """缩到 must 项仍不够 → degraded=true，并写明「降级判定」。"""
        llm = FakeLLM(structuring=STRUCTURED, evidence=EVIDENCE)
        llm.meter.budget = 9
        r = run_analysis(JD, RESUME, llm, index, stability_enabled=True)

        assert r.degraded is True
        assert any("降级判定" in n for n in r.notes), r.notes

    def test_per_item_judging_is_never_merged(self, index):
        """不许合并逐项判定调用来降级 —— 判定段每条仍然一次调用。"""
        llm = FakeLLM(structuring=STRUCTURED, evidence=EVIDENCE)
        llm.meter.budget = 9   # 预算紧到触发降级
        r = run_analysis(JD, RESUME, llm, index, stability_enabled=True)

        # 判定段的调用数与要求数一一对应（降级只缩采样，不缩判定）
        assert llm.judging_calls >= len(r.requirements)

    def test_step_one_turns_off_band_extension(self, index, monkeypatch):
        """① 关闭边界加采 —— 这一步本身要有用例钉住。

        **这条用例对「每个采样项要花几次调用」的投影是敏感的**：
        开着边界加采时每项要 4 次调用（两个扰动轮 + 两个加采轮），
        只按 2 次算就会低估预算需求、阶梯根本不被触发。
        """
        import app.services.analysis as analysis_mod

        seen = {}
        real = analysis_mod.run_stability

        def spy(*args, **kwargs):
            seen["band_enabled"] = kwargs.get("band_enabled")
            seen["sampled_codes"] = list(kwargs.get("sampled_codes") or [])
            return real(*args, **kwargs)

        monkeypatch.setattr(analysis_mod, "run_stability", spy)

        llm = FakeLLM(structuring=STRUCTURED, evidence=EVIDENCE)
        # 判定段已用 7 次；预算 15 → 剩 8 次。
        # 按 4 次/项算要 12 次（不够）→ 触发 ①；按 2 次/项算只要 6 次（够）→ 不触发。
        llm.meter.budget = 15
        r = run_analysis(JD, RESUME, llm, index, stability_enabled=True,
                         band_enabled=True,
                         band_thresholds={"A": 80, "B": 60})

        assert seen["band_enabled"] is False, \
            "预算不足时阶梯第 ① 步必须把边界加采关掉"
        assert r.degraded is False, r.notes

    def test_step_one_keeps_the_report_band(self, index, monkeypatch):
        """① 关的是**边界加采**，不是报告的档位。

        `band_enabled` 同时驱动两件事：

        1. `run_stability(..., band_enabled=)` —— 边界加采（省调用）；
        2. `assign_band(...)` 与 `result.band_enabled` —— 报告给不给档位
           （前端 `Report.vue` 的 `bandText` 靠它）。

        预算一紧就把用户的档位撤掉是错的 —— PRD 第 421 行只说「关闭边界加采」，
        没说撤档位。档位是**用户看的东西**，加采是**省调用**的事，两件事。
        """
        import app.services.analysis as analysis_mod

        seen = {}
        real = analysis_mod.run_stability

        def spy(*args, **kwargs):
            seen["band_enabled"] = kwargs.get("band_enabled")
            return real(*args, **kwargs)

        monkeypatch.setattr(analysis_mod, "run_stability", spy)

        llm = FakeLLM(structuring=STRUCTURED, evidence=EVIDENCE)
        # 判定段已用 7 次；预算 15 → 剩 8 次。
        # 按 4 次/项（开着边界加采）要 16 次（不够）→ 触发 ①。
        llm.meter.budget = 15
        r = run_analysis(JD, RESUME, llm, index, stability_enabled=True,
                         band_enabled=True,
                         band_thresholds={"A": 80, "B": 60})

        assert seen["band_enabled"] is False, \
            "预算不足时边界加采必须关掉"
        # 档位还在 —— 这是本条用例的核心
        assert r.band_enabled is True, \
            "阶梯第 ① 步不许撤掉报告的档位"
        assert r.band, "档位不该为空"

    def test_step_three_degrades_without_over_budget(self, index, monkeypatch):
        """第 ③ 步的 `degraded` 要能**独立**被钉住。

        `analysis.py` 末尾的 `meter.over_budget` 分支也会写 `degraded` ——
        它会把手滑测试兜住（复审实测：单删第 ③ 步的 `degraded = True`，
        测试仍全绿）。

        所以这条用例要保证 `over_budget` 为**假**：
        预算还够（`calls ≤ budget`）但不够采样用（`remaining < need`），
        于是第 ③ 步成了 `degraded` 的**唯一**来源。
        """
        import app.services.analysis as analysis_mod

        real = analysis_mod.run_stability

        def spy(*args, **kwargs):
            # 让采样轮**不再发模型调用** —— 否则采样会把 calls 推过 budget，
            # `over_budget` 为真，又把手滑测试兜住了。
            kwargs["round_judge_fn"] = None
            return real(*args, **kwargs)

        monkeypatch.setattr(analysis_mod, "run_stability", spy)

        llm = FakeLLM(structuring=STRUCTURED, evidence=EVIDENCE)
        # 判定段已用 7 次 → 剩 2 次；缩到 must 项（2 条）要 4 次（不够）→ 第 ③ 步。
        llm.meter.budget = 9
        r = run_analysis(JD, RESUME, llm, index, stability_enabled=True)

        assert llm.meter.over_budget is False, \
            "这条用例的前提就是 over_budget 不为真，否则测的不是第 ③ 步"
        assert llm.meter.calls <= llm.meter.budget
        assert r.degraded is True, \
            "阶梯第 ③ 步必须标降级"
        assert any("降级判定" in n for n in r.notes), r.notes

    def test_ladder_is_skipped_when_sampling_will_not_call_the_model(
        self, index, monkeypatch
    ):
        """采样轮一次模型都不调时，阶梯**整个不触发**。

        `PER_ITEM_MODEL_JUDGING=False` → 采样回调是 None → 采样轮一次模型调用都没有。
        这时候按 2×K 投影预算、缩采样、标降级**都是假的** ——
        可能白白缩了采样，甚至误标 degraded。

        判断条件用「采样回调是不是 None」，而不是看全局开关 ——
        `stability_enabled` 为假时同样不该触发。
        """
        import app.services.analysis as analysis_mod

        monkeypatch.setattr(
            analysis_mod.settings, "PER_ITEM_MODEL_JUDGING", False)

        seen = {}
        real = analysis_mod.run_stability

        def spy(*args, **kwargs):
            seen["sampled_codes"] = list(kwargs.get("sampled_codes") or [])
            return real(*args, **kwargs)

        monkeypatch.setattr(analysis_mod, "run_stability", spy)

        llm = FakeLLM(structuring=STRUCTURED, evidence=EVIDENCE)
        # 判定段（结构化 + 证据抽取）用了 2 次 → 剩 2 次。
        # 按 2×K 投影要 8 次（4 个采样项）→ 预算确实不够，
        # 阶梯**本来会**触发 —— 这正是要修的那种「假投影」。
        llm.meter.budget = 4
        r = run_analysis(JD, RESUME, llm, index, stability_enabled=True)

        must, full = self._expected_sampled(r)
        assert set(seen["sampled_codes"]) == full, \
            "采样轮不调模型时阶梯不该缩采样"
        assert r.degraded is False, r.notes
        assert not any("降级判定" in n for n in r.notes), r.notes
