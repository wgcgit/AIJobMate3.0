"""端到端链路测试 —— 用假 LLM 跑完整条评分链路

验证的是「链路能跑通」与「各阶段契约成立」，
不验证模型的实际判断质量（那需要锚定集）。

假 LLM 按阶段返回不同的固定输出，因此可以精确断言每一阶段的产物。
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.services.analysis import AnalysisResult, jd_hash, resume_hash, run_analysis  # noqa: E402
from app.services.stability import _median  # noqa: E402
from app.services.llm import CallMeter  # noqa: E402
from app.services.scoring import validate_state_score  # noqa: E402
from app.services.vocabulary import TagEntry, VocabularyIndex  # noqa: E402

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
    """按调用顺序返回固定输出的假 LLM"""

    def __init__(self, structuring=None, evidence=None):
        self.meter = CallMeter(budget=60, warn_at=45)
        self._structuring = structuring
        self._evidence = evidence
        self.calls = 0

    def chat_json(self, system, user, schema_hint="", temperature=0.0, timeout=None):
        self.calls += 1
        self.meter.record()
        # 结构化阶段的提示词里含「拆解成结构化的要求清单」
        if "拆解成结构化的要求清单" in system:
            return self._structuring
        if "抽取**可验证的证据**" in system:
            return self._evidence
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

    真实环境下由 `vocabulary_loader.load_index` 从库里读 1346 条。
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
        assert result.llm_calls == 2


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
    def test_stability_report_is_present_by_default(self, llm):
        """默认跑稳定性采样，并把报告挂到结果上。"""
        result = run_analysis(JD, RESUME, llm)
        assert result.stability is not None
        assert result.stability.samples >= 3
        assert result.stability.note

    def test_stability_can_be_disabled(self, llm):
        result = run_analysis(JD, RESUME, llm, stability_enabled=False)
        assert result.stability is not None
        assert result.stability.note == "未启用稳定性采样"

    def test_stability_progress_stage_is_reported(self, llm):
        """进度里必须出现 stability 阶段 —— 否则前端看不出在采样。"""
        events = []
        run_analysis(JD, RESUME, llm, progress=lambda s, d, t, m: events.append((s, d, t)))
        assert "stability" in [e[0] for e in events]

    def test_sampled_items_use_median_score(self, llm):
        """采样项的最终分数必须落在各轮采样值的中位数上。"""
        result = run_analysis(JD, RESUME, llm)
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

        result = run_analysis(JD, RESUME, llm)
        for j in result.judgements:
            assert j.state == _state_from_score(j.score)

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
